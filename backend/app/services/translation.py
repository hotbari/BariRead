"""선택 영역 번역과 번역 조회(PRD 2.4, 5.2 translations, 6.4 번역 요청).

번역 요청 하나의 순서:
1. 본인 문서의 세그먼트·선택 위치를 단어·문장 분석과 같은 규칙으로 검증하고 서버가 문맥을 만든다
   (app/services/ai.py selection_context: 404·409·422).
2. 캐시 키(사용자·문서·세그먼트·언어쌍·모델·effort·프롬프트 버전·원문·문맥의 SHA-256)로 본인
   translations 행을 찾는다. 있으면 공급자를 부르지 않고 그 행을 돌려준다(한도에 세지 않는다).
3. 없으면 app/services/ai.py generate로 동시 호출 자리·일일 한도 안에서 공급자를 부르고, 결과를
   translations에 넣는다. 같은 입력의 동시 요청이 먼저 넣었으면 그 행을 돌려준다.

원문은 응답에서 번역문으로 바뀌지 않는다: 행은 원문(source_text)과 번역문(translated_text)을 함께
담는다. 모든 조회는 인증된 사용자의 user_id로 직접 거른다(RLS에 기대지 않는다).
"""

import hashlib
import json
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ai.context import AnalysisContext
from app.ai.gate import AIGate
from app.ai.prompts import TRANSLATION_PROMPT, TranslationOutput, build_translation_request
from app.ai.provider import AIProvider
from app.models import Document, Translation
from app.services.ai import Selection, generate, record_cache_hit, selection_context
from app.services.documents import get_owned_document

# 문서 언어를 감지하지 않으므로(documents.source_language가 비어 있음) 원문 언어는 BCP 47의
# "결정되지 않음"으로 적는다.
UNDETERMINED_LANGUAGE = "und"


@dataclass(frozen=True)
class TranslationResult:
    translation: Translation
    cached: bool


def translation_cache_key(
    user_id: uuid.UUID,
    selection: Selection,
    source_language: str,
    model: str,
    effort: str,
    text: str,
    context: AnalysisContext,
) -> str:
    payload = {
        "user_id": str(user_id),
        "kind": TRANSLATION_PROMPT.kind,
        "document_id": str(selection.document_id),
        "segment_id": str(selection.segment_id),
        "source_language": source_language,
        "target_language": selection.target_language,
        "model": model,
        "effort": effort,
        "prompt_version": TRANSLATION_PROMPT.version,
        "source_text": text,
        "context": context.model_dump(),
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def _find(session: Session, user_id: uuid.UUID, key: str) -> Translation | None:
    return session.scalar(
        select(Translation).where(Translation.user_id == user_id, Translation.cache_key == key)
    )


def translate_selection(
    session: Session,
    provider: AIProvider,
    gate: AIGate,
    *,
    user_id: uuid.UUID,
    selection: Selection,
    effort: str,
    daily_limit: int,
    no_response_allowance: int,
) -> TranslationResult:
    text, context = selection_context(session, user_id, "translation", selection)
    source_language = (
        session.scalar(select(Document.source_language).where(Document.id == selection.document_id))
        or UNDETERMINED_LANGUAGE
    )
    key = translation_cache_key(
        user_id, selection, source_language, provider.model, effort, text, context
    )
    if (cached := _find(session, user_id, key)) is not None:
        record_cache_hit(session, user_id, TRANSLATION_PROMPT.kind, provider.model)
        return TranslationResult(cached, cached=True)

    request = build_translation_request(
        TRANSLATION_PROMPT, context, text, selection.target_language
    )
    output = generate(
        session,
        provider,
        gate,
        user_id=user_id,
        request=request,
        daily_limit=daily_limit,
        no_response_allowance=no_response_allowance,
    )
    assert isinstance(output, TranslationOutput)
    # 같은 입력의 동시 요청이 먼저 넣었으면 그 행을 둔다.
    session.execute(
        insert(Translation)
        .values(
            user_id=user_id,
            document_id=selection.document_id,
            segment_id=selection.segment_id,
            source_text=text,
            translated_text=output.translation,
            source_language=source_language,
            target_language=selection.target_language,
            model=provider.model,
            cache_key=key,
            prompt_version=TRANSLATION_PROMPT.version,
            terms=[term.model_dump() for term in output.terms],
            context=context.model_dump(),
        )
        .on_conflict_do_nothing(constraint="uq_translations_user_cache_key")
    )
    session.commit()
    saved = _find(session, user_id, key)
    assert saved is not None
    return TranslationResult(saved, cached=False)


def list_translations(
    session: Session,
    user_id: uuid.UUID,
    *,
    document_id: uuid.UUID | None,
    segment_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> tuple[list[Translation], int]:
    """본인 번역을 최근 것부터. document_id가 남의 문서·없는 문서면 NotFoundError."""
    if document_id is not None:
        get_owned_document(session, user_id, document_id)
    conditions = [Translation.user_id == user_id]
    if document_id is not None:
        conditions.append(Translation.document_id == document_id)
    if segment_id is not None:
        conditions.append(Translation.segment_id == segment_id)
    total = session.scalar(select(func.count()).select_from(Translation).where(*conditions))
    items = session.scalars(
        select(Translation)
        .where(*conditions)
        .order_by(Translation.created_at.desc(), Translation.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return list(items), total or 0
