"""선택 영역 분석(PRD 2.3)과 AI 사용량·일일 한도·캐시(PRD 6.4).

분석 요청 하나의 순서:
1. 본인 문서의 세그먼트를 찾고(없거나 남의 것이면 404), READY가 아니면 409, 선택 위치의 텍스트가
   selected_text와 다르면 422.
2. 세그먼트와 앞뒤 세그먼트로 문맥을 만들고(app/ai/context.py) 프롬프트를 만든다.
3. 캐시 키(사용자·종류·모델·effort·프롬프트 버전·목표 언어·선택 텍스트·문맥의 해시)로 캐시를 찾는다.
   있으면 공급자를 부르지 않고 돌려주며 cache_hit 행만 남긴다(한도·토큰에 세지 않는다).
4. 동시 호출 자리(app/ai/gate.py)를 잡는다. 프로세스 전체나 그 사용자의 상한이 차 있으면 503
   AI_BUSY로 바로 거절한다(한도에 세지 않는다).
5. 사용자 행을 잠그고 오늘(UTC) 요청 수를 세어 한도를 넘으면 429, 아니면 사용량 행(토큰 0)을
   넣고 커밋한다. 같은 사용자의 동시 요청은 잠금에서 차례로 세므로 한도를 넘지 않는다.
6. 트랜잭션 밖에서 공급자를 부른다(검증 실패면 한 번 더). 성공하면 토큰을 채우고 캐시에 넣는다.
   실패하면 공급자가 돌려준 토큰이 있으면 채운다(한도에 센다). 없으면(연결 실패·5xx·시간 초과)
   no_response로 표시한다. 공급자가 처리·청구했을 수 있으므로 하루 허용분
   (no_response_allowance)을 넘는 만큼은 한도에 센다.

번역(app/services/translation.py, app/services/full_translation.py)과 개인별 예문
(app/services/personalized_examples.py)도 4~6을 generate로 함께 쓴다.

모든 조회는 인증된 사용자의 user_id로 직접 거른다(RLS에 기대지 않는다, backend/README.md).
"""

import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ai.context import AnalysisContext, build_context
from app.ai.errors import AIError, AIInvalidResponseError
from app.ai.gate import AIGate
from app.ai.prompts import SENTENCE_PROMPT, WORD_PROMPT, PromptSpec, build_request
from app.ai.provider import AIKind, AIProvider, AIRequest, TokenUsage
from app.errors import AIDailyLimitError, ConflictError, FieldValueError, NotFoundError
from app.models import AICache, AIUsage, Document, DocumentSegment, User

PROMPTS: dict[AIKind, PromptSpec] = {
    "word_analysis": WORD_PROMPT,
    "sentence_analysis": SENTENCE_PROMPT,
}
# 응답이 스키마 검증을 통과하지 못했을 때 다시 부르는 횟수
VALIDATION_RETRIES = 1


@dataclass(frozen=True)
class Selection:
    document_id: uuid.UUID
    segment_id: uuid.UUID
    selected_text: str
    start_offset: int
    end_offset: int
    target_language: str


@dataclass(frozen=True)
class Analysis:
    output: BaseModel
    context: AnalysisContext
    cached: bool
    model: str


@dataclass(frozen=True)
class DailyUsage:
    day: date
    request_count: int
    cache_hits: int
    input_tokens: int
    output_tokens: int
    resets_at: datetime


def _utc_today() -> tuple[datetime, datetime]:
    """오늘(UTC)의 시작과 다음 날 시작(한도 초기화 시각)."""
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


def _neighbor_text(session: Session, document_id: uuid.UUID, index: int) -> str | None:
    return session.scalar(
        select(DocumentSegment.original_text).where(
            DocumentSegment.document_id == document_id, DocumentSegment.segment_index == index
        )
    )


def selection_context(
    session: Session, user_id: uuid.UUID, kind: AIKind, selection: Selection
) -> tuple[str, AnalysisContext]:
    """검증한 선택 텍스트(앞뒤 공백 제거)와 서버가 만든 문맥."""
    row = session.execute(
        select(DocumentSegment, Document.status)
        .join(Document, Document.id == DocumentSegment.document_id)
        .where(
            DocumentSegment.id == selection.segment_id,
            DocumentSegment.document_id == selection.document_id,
            Document.user_id == user_id,
        )
    ).one_or_none()
    if row is None:
        raise NotFoundError("문서 또는 세그먼트를 찾을 수 없다")
    segment, status = row
    if status != "READY":
        raise ConflictError("본문 처리가 끝난(READY) 문서만 분석할 수 있다")

    start, end = selection.start_offset, selection.end_offset
    if end > len(segment.original_text) or segment.original_text[start:end] != (
        selection.selected_text
    ):
        raise FieldValueError(
            "selected_text",
            "선택 텍스트가 세그먼트의 start_offset~end_offset 위치 텍스트와 다르다",
            selection.selected_text,
        )
    text = selection.selected_text.strip()
    if not any(char.isalnum() for char in text):
        raise FieldValueError("selected_text", "분석할 글자가 없다", selection.selected_text)
    if kind == "word_analysis" and any(char.isspace() for char in text):
        raise FieldValueError(
            "selected_text",
            "단어 분석은 한 단어만 받는다. 여러 단어는 문장 분석을 쓴다",
            selection.selected_text,
        )

    context = build_context(
        segment.original_text,
        start,
        end,
        _neighbor_text(session, segment.document_id, segment.segment_index - 1),
        _neighbor_text(session, segment.document_id, segment.segment_index + 1),
    )
    return text, context


def cache_key(
    user_id: uuid.UUID,
    model: str,
    effort: str,
    spec: PromptSpec,
    target_language: str,
    text: str,
    context: AnalysisContext,
) -> str:
    payload = {
        "user_id": str(user_id),
        "kind": spec.kind,
        "model": model,
        "effort": effort,
        "prompt_version": spec.version,
        "target_language": target_language,
        "selected_text": text,
        "context": context.model_dump(),
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def _counted_requests(
    session: Session, user_id: uuid.UUID, since: datetime, no_response_allowance: int
) -> int:
    """since 이후 한도에 세는 요청 수. 응답 없는 실패는 허용분을 넘는 만큼만 센다."""
    answered, no_response = session.execute(
        select(
            func.count().filter(AIUsage.cache_hit.is_(False), AIUsage.no_response.is_(False)),
            func.count().filter(AIUsage.no_response.is_(True)),
        ).where(AIUsage.user_id == user_id, AIUsage.created_at >= since)
    ).one()
    return answered + max(0, no_response - no_response_allowance)


def _reserve_request(
    session: Session,
    user_id: uuid.UUID,
    kind: AIKind,
    model: str,
    daily_limit: int,
    no_response_allowance: int,
) -> uuid.UUID:
    """한도 안이면 토큰 0인 사용량 행을 넣고 커밋해 id를 돌려준다. 넘으면 AIDailyLimitError."""
    # 같은 사용자의 동시 요청이 함께 세어 한도를 넘지 않도록 커밋까지 사용자 행을 잠근다.
    session.execute(select(User.id).where(User.id == user_id).with_for_update())
    start, resets_at = _utc_today()
    if _counted_requests(session, user_id, start, no_response_allowance) >= daily_limit:
        session.rollback()
        raise AIDailyLimitError(resets_at)
    usage = AIUsage(user_id=user_id, kind=kind, model=model, cache_hit=False)
    session.add(usage)
    session.flush()
    usage_id = usage.id
    session.commit()
    return usage_id


# 스키마 검증을 통과한 결과의 추가 검사. 문제가 있으면 그 설명(로그용), 없으면 None을 돌려준다.
OutputCheck = Callable[[BaseModel], str | None]


def _call_provider(
    provider: AIProvider, request: AIRequest, check: OutputCheck | None = None
) -> tuple[BaseModel, TokenUsage]:
    """검증 실패면 VALIDATION_RETRIES번 더 부른다. 실패의 usage는 모든 시도의 합으로 바꾼다.

    check가 문제를 돌려준 결과도 검증 실패(AIInvalidResponseError)로 본다.
    """
    spent = TokenUsage()
    attempt = 0
    while True:
        try:
            result = provider.generate(request)
            if check is not None and (problem := check(result.output)) is not None:
                raise AIInvalidResponseError(problem, usage=result.usage)
        except AIInvalidResponseError as exc:
            spent += exc.usage or TokenUsage()
            if attempt < VALIDATION_RETRIES:
                attempt += 1
                continue
            exc.usage = spent
            raise
        except AIError as exc:
            exc.usage = spent + (exc.usage or TokenUsage())
            raise
        return result.output, spent + result.usage


def _record_failure(session: Session, usage_id: uuid.UUID, usage: TokenUsage | None) -> None:
    session.rollback()
    if usage is None or usage == TokenUsage():
        # 토큰을 돌려받지 못한 실패(연결 실패·5xx·시간 초과 등). 공급자가 처리했을 수 있으므로
        # 지우지 않고 표시해, 하루 허용분을 넘으면 한도에 센다(_counted_requests).
        session.execute(update(AIUsage).where(AIUsage.id == usage_id).values(no_response=True))
    else:
        session.execute(
            update(AIUsage)
            .where(AIUsage.id == usage_id)
            .values(input_tokens=usage.input_tokens, output_tokens=usage.output_tokens)
        )
    session.commit()


def record_cache_hit(session: Session, user_id: uuid.UUID, kind: AIKind, model: str) -> None:
    """캐시 적중을 사용량에 남긴다(토큰 0, 한도에 세지 않는다)."""
    session.add(AIUsage(user_id=user_id, kind=kind, model=model, cache_hit=True))
    session.commit()


def generate(
    session: Session,
    provider: AIProvider,
    gate: AIGate,
    *,
    user_id: uuid.UUID,
    request: AIRequest,
    daily_limit: int,
    no_response_allowance: int,
    wait_seconds: float = 0,
    background: bool = False,
    check: OutputCheck | None = None,
) -> BaseModel:
    """동시 호출 자리와 일일 한도 안에서 공급자를 부르고 사용량을 기록(커밋)한다.

    자리가 wait_seconds 안에 나지 않으면 AIBusyError, 한도를 넘으면 AIDailyLimitError, 공급자
    실패는 AIError다. 캐시 확인과 결과 저장은 부르는 쪽이 한다. background는 전체 번역처럼 사용자가
    응답을 기다리지 않는 호출이며 대화형 호출 몫을 비워 두고 자리를 잡는다(app/ai/gate.py). check는
    스키마로 표현하지 못한 검사(설정값 상한 등)이며 실패하면 검증 실패와 같게 다시 부른다.
    """
    with gate.slot(user_id, wait_seconds=wait_seconds, background=background):
        usage_id = _reserve_request(
            session, user_id, request.kind, provider.model, daily_limit, no_response_allowance
        )
        try:
            output, spent = _call_provider(provider, request, check)
        except Exception as exc:
            _record_failure(session, usage_id, exc.usage if isinstance(exc, AIError) else None)
            raise
    session.execute(
        update(AIUsage)
        .where(AIUsage.id == usage_id)
        .values(input_tokens=spent.input_tokens, output_tokens=spent.output_tokens)
    )
    session.commit()
    return output


def analyze(
    session: Session,
    provider: AIProvider,
    gate: AIGate,
    *,
    user_id: uuid.UUID,
    kind: AIKind,
    selection: Selection,
    effort: str,
    daily_limit: int,
    no_response_allowance: int,
) -> Analysis:
    spec = PROMPTS[kind]
    text, context = selection_context(session, user_id, kind, selection)
    key = cache_key(user_id, provider.model, effort, spec, selection.target_language, text, context)

    cached = session.scalar(
        select(AICache.result).where(AICache.user_id == user_id, AICache.cache_key == key)
    )
    if cached is not None:
        record_cache_hit(session, user_id, kind, provider.model)
        return Analysis(spec.output_schema.model_validate(cached), context, True, provider.model)

    output = generate(
        session,
        provider,
        gate,
        user_id=user_id,
        request=build_request(spec, context, text, selection.target_language),
        daily_limit=daily_limit,
        no_response_allowance=no_response_allowance,
    )
    # 같은 입력의 동시 요청이 먼저 넣었으면 그 결과를 둔다.
    session.execute(
        insert(AICache)
        .values(
            user_id=user_id,
            document_id=selection.document_id,
            kind=kind,
            cache_key=key,
            model=provider.model,
            prompt_version=spec.version,
            result=output.model_dump(mode="json"),
        )
        .on_conflict_do_nothing(constraint="uq_ai_cache_user_key")
    )
    session.commit()
    return Analysis(output, context, False, provider.model)


def get_daily_usage(session: Session, user_id: uuid.UUID, no_response_allowance: int) -> DailyUsage:
    start, resets_at = _utc_today()
    row = session.execute(
        select(
            func.count().filter(AIUsage.cache_hit.is_(True)),
            func.coalesce(func.sum(AIUsage.input_tokens), 0),
            func.coalesce(func.sum(AIUsage.output_tokens), 0),
        ).where(AIUsage.user_id == user_id, AIUsage.created_at >= start)
    ).one()
    request_count = _counted_requests(session, user_id, start, no_response_allowance)
    return DailyUsage(start.date(), request_count, *row, resets_at=resets_at)
