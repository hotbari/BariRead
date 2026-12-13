from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.ai.gate import AIGate
from app.ai.provider import AIKind, AIProvider
from app.api.common import NOT_FOUND, ErrorDetail, get_ai_gate, get_ai_provider
from app.auth import CurrentUser, get_current_user
from app.config import Settings, get_settings
from app.db import get_session
from app.schemas import (
    AIDailyLimitDetail,
    AIErrorDetail,
    AIUsageRead,
    AnalysisRequest,
    PersonalizedExamplesRead,
    PersonalizedExamplesRequest,
    SentenceAnalysisRead,
    WordAnalysisRead,
)
from app.services import ai as service
from app.services import personalized_examples

router = APIRouter(prefix="/ai", tags=["ai"])

ANALYSIS_RESPONSES: dict[int | str, dict[str, Any]] = {
    **NOT_FOUND,
    409: {"model": ErrorDetail, "description": "본문 처리가 끝나지 않은(READY가 아닌) 문서"},
    413: {"model": ErrorDetail, "description": "선택 텍스트가 글자 수 상한보다 김"},
    422: {
        "description": "요청 값 검증 실패(선택 텍스트가 세그먼트의 해당 위치와 다름 등, detail "
        "배열) 또는 AI가 분석을 거부함(code AI_REFUSED)",
        "content": {
            "application/json": {
                "schema": {
                    "anyOf": [
                        {"$ref": "#/components/schemas/HTTPValidationError"},
                        {"$ref": "#/components/schemas/AIErrorDetail"},
                    ]
                }
            }
        },
    },
    429: {"model": AIDailyLimitDetail, "description": "오늘의 AI 호출 한도 초과(Retry-After 포함)"},
    502: {
        "model": AIErrorDetail,
        "description": "AI 응답이 검증을 통과하지 못함(AI_INVALID_RESPONSE, 재시도 가능) 또는 "
        "공급자 설정 오류(AI_PROVIDER_ERROR)",
    },
    503: {
        "model": AIErrorDetail,
        "description": "AI 공급자 일시 오류(AI_UNAVAILABLE, Retry-After가 있을 수 있다) 또는 동시 "
        "AI 호출 상한 초과(AI_BUSY, Retry-After 포함). 둘 다 재시도 가능",
    },
    504: {"model": AIErrorDetail, "description": "AI 응답 시간 초과(AI_TIMEOUT)"},
}
# 개인별 예문: 선택 위치가 없으므로 409·413이 없고, 404는 없거나 남의 단어다.
EXAMPLES_RESPONSES: dict[int | str, dict[str, Any]] = {
    status_code: response
    for status_code, response in ANALYSIS_RESPONSES.items()
    if status_code not in (409, 413)
} | {
    422: {
        **ANALYSIS_RESPONSES[422],
        "description": "요청 값 검증 실패(detail 배열) 또는 AI가 예문 생성을 거부함(code "
        "AI_REFUSED)",
    }
}


def _analyze(
    kind: AIKind,
    body: AnalysisRequest,
    max_chars: int,
    user: CurrentUser,
    session: Session,
    provider: AIProvider,
    gate: AIGate,
    settings: Settings,
) -> service.Analysis:
    if len(body.selected_text) > max_chars:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE, f"선택 텍스트가 너무 길다(최대 {max_chars}자)"
        )
    selection = service.Selection(
        document_id=body.document_id,
        segment_id=body.segment_id,
        selected_text=body.selected_text,
        start_offset=body.start_offset,
        end_offset=body.end_offset,
        target_language=body.target_language,
    )
    return service.analyze(
        session,
        provider,
        gate,
        user_id=user.id,
        kind=kind,
        selection=selection,
        effort=settings.ai_effort,
        daily_limit=settings.ai_daily_request_limit,
        no_response_allowance=settings.ai_daily_no_response_allowance,
    )


def _info(body: AnalysisRequest, analysis: service.Analysis) -> dict[str, Any]:
    return {
        "selected_text": body.selected_text.strip(),
        "context": analysis.context,
        "cached": analysis.cached,
        "model": analysis.model,
    }


@router.post("/word-analysis", responses=ANALYSIS_RESPONSES)
def analyze_word(
    body: AnalysisRequest,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    provider: Annotated[AIProvider, Depends(get_ai_provider)],
    gate: Annotated[AIGate, Depends(get_ai_gate)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> WordAnalysisRead:
    """선택한 단어 하나를 문맥과 함께 분석한다(PRD 2.3 단어 선택).

    selected_text는 공백 없는 한 단어여야 한다(아니면 422). 같은 입력의 결과는 캐시에서 돌려주고
    AI를 부르지 않는다.
    """
    analysis = _analyze(
        "word_analysis", body, settings.ai_word_max_chars, user, session, provider, gate, settings
    )
    return WordAnalysisRead(**analysis.output.model_dump(), **_info(body, analysis))


@router.post("/sentence-analysis", responses=ANALYSIS_RESPONSES)
def analyze_sentence(
    body: AnalysisRequest,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    provider: Annotated[AIProvider, Depends(get_ai_provider)],
    gate: Annotated[AIGate, Depends(get_ai_gate)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SentenceAnalysisRead:
    """선택한 문장(문장 일부·여러 문장도 된다)을 번역하고 분석한다(PRD 2.3 문장 선택)."""
    analysis = _analyze(
        "sentence_analysis",
        body,
        settings.ai_sentence_max_chars,
        user,
        session,
        provider,
        gate,
        settings,
    )
    return SentenceAnalysisRead(**analysis.output.model_dump(), **_info(body, analysis))


@router.post("/personalized-examples", responses=EXAMPLES_RESPONSES)
def create_personalized_examples(
    body: PersonalizedExamplesRequest,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    provider: Annotated[AIProvider, Depends(get_ai_provider)],
    gate: Annotated[AIGate, Depends(get_ai_gate)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PersonalizedExamplesRead:
    """본인이 저장한 단어와 그 문맥(최근 3개)을 참고해 새 예문을 만든다(PRD 2.7).

    사용량·일일 한도·캐시·동시 호출 상한은 단어·문장 분석과 같다. 같은 입력(단어·문맥·설정·목표
    언어)의 결과는 캐시에서 돌려주고 AI를 부르지 않는다. 사용자의 영어 수준을 진단하지 않는다.
    """
    result = personalized_examples.generate_examples(
        session,
        provider,
        gate,
        user_id=user.id,
        vocabulary_id=body.vocabulary_id,
        target_language=body.target_language,
        count=settings.ai_personalized_example_count,
        max_chars=settings.ai_personalized_example_max_chars,
        effort=settings.ai_effort,
        daily_limit=settings.ai_daily_request_limit,
        no_response_allowance=settings.ai_daily_no_response_allowance,
    )
    return PersonalizedExamplesRead(
        vocabulary_id=body.vocabulary_id,
        term=result.word.term,
        lemma=result.word.lemma or result.word.term,
        examples=result.output.examples,
        contexts_used=result.contexts_used,
        cached=result.cached,
        model=result.model,
    )


@router.get("/usage")
def read_usage(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AIUsageRead:
    """본인의 오늘(UTC) AI 사용량과 한도, 초기화 시각."""
    usage = service.get_daily_usage(session, user.id, settings.ai_daily_no_response_allowance)
    limit = settings.ai_daily_request_limit
    return AIUsageRead(
        day=usage.day,
        request_count=usage.request_count,
        request_limit=limit,
        remaining=max(0, limit - usage.request_count),
        cache_hits=usage.cache_hits,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        resets_at=usage.resets_at,
    )
