import json
import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.common import NOT_FOUND, ErrorDetail, get_now
from app.auth import CurrentUser, get_current_user
from app.config import Settings, get_settings
from app.db import get_session
from app.models import Vocabulary
from app.schemas import (
    ReviewCreate,
    ReviewQueue,
    ReviewRead,
    ReviewResult,
    VocabularyContextRead,
    VocabularyCreate,
    VocabularyDetail,
    VocabularyPage,
    VocabularyRead,
    VocabularySaveResult,
    VocabularyStatus,
    VocabularyUpdate,
)
from app.services import reviews
from app.services import vocabulary as service
from app.services.ai import Selection

router = APIRouter(prefix="/vocabulary", tags=["vocabulary"])
reviews_router = APIRouter(prefix="/reviews", tags=["reviews"])

SAVE_RESPONSES: dict[int | str, dict[str, Any]] = {
    **NOT_FOUND,
    200: {
        "model": VocabularySaveResult,
        "description": "이미 저장한 단어(기본형)라 문맥만 더했거나(CONTEXT_ADDED) 같은 위치를 이미 "
        "저장함(ALREADY_SAVED)",
    },
    409: {
        "model": ErrorDetail,
        "description": "본문 처리가 끝나지 않은(READY가 아닌) 문서이거나 저장하는 사이에 단어가 "
        "삭제됨",
    },
    413: {"model": ErrorDetail, "description": "필드가 글자 수 상한보다 김"},
}
REVIEW_RESPONSES: dict[int | str, dict[str, Any]] = {
    **NOT_FOUND,
    409: {
        "model": ErrorDetail,
        "description": "아직 복습 시각(next_review_at) 전인 단어. 이미 평가한 단어를 다시 평가해도 "
        "이 응답이며 일정은 바뀌지 않는다",
    },
}


def _too_large(field: str, max_chars: int) -> HTTPException:
    return HTTPException(
        status.HTTP_413_CONTENT_TOO_LARGE, f"{field}이(가) 너무 길다(최대 {max_chars}자)"
    )


def _check_lengths(body: VocabularyCreate, settings: Settings) -> None:
    for field in ("selected_text", "lemma"):
        if len(getattr(body, field)) > settings.ai_word_max_chars:
            raise _too_large(field, settings.ai_word_max_chars)
    max_chars = settings.vocabulary_max_chars
    for field in ("contextual_meaning", "dictionary_definition", "etymology", "note"):
        if len(getattr(body, field) or "") > max_chars:
            raise _too_large(field, max_chars)
    for field in ("related_words", "example_sentences"):
        items = [item.model_dump() for item in getattr(body, field)]
        if len(json.dumps(items, ensure_ascii=False)) > max_chars:
            raise _too_large(field, max_chars)


def _read(word: Vocabulary, context_count: int) -> VocabularyRead:
    return VocabularyRead(
        id=word.id,
        term=word.term,
        lemma=word.lemma or word.term,
        part_of_speech=word.part_of_speech,
        dictionary_definition=word.definition,
        etymology=word.etymology,
        etymology_uncertain=word.etymology_uncertain,
        related_words=word.related_words or [],
        example_sentences=word.example_sentences or [],
        note=word.note,
        status=word.status,
        review_step=word.review_step,
        next_review_at=word.next_review_at,
        context_count=context_count,
        created_at=word.created_at,
    )


def _detail(entry: service.Entry) -> VocabularyDetail:
    return VocabularyDetail(
        **_read(entry.vocabulary, len(entry.contexts)).model_dump(),
        contexts=[VocabularyContextRead.model_validate(c) for c in entry.contexts],
    )


@router.post("", status_code=status.HTTP_201_CREATED, responses=SAVE_RESPONSES)
def save_word(
    body: VocabularyCreate,
    response: Response,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    now: Annotated[datetime, Depends(get_now)],
) -> VocabularySaveResult:
    """단어를 문맥과 함께 저장한다(PRD 2.5). AI를 부르지 않는다.

    같은 단어(기본형 정규화 기준)를 이미 저장했으면 새 단어를 만들지 않고 이번 문맥만 더한다(200).
    처음 저장한 단어는 신규(NEW)이며 첫 복습은 다음 날이다(201).
    """
    _check_lengths(body, settings)
    saved = service.save_word(
        session,
        user.id,
        Selection(
            document_id=body.document_id,
            segment_id=body.segment_id,
            selected_text=body.selected_text,
            start_offset=body.start_offset,
            end_offset=body.end_offset,
            # 저장은 AI를 부르지 않으므로 목표 언어를 쓰지 않는다.
            target_language="",
        ),
        service.WordEntry(
            lemma=body.lemma,
            part_of_speech=body.part_of_speech,
            contextual_meaning=body.contextual_meaning,
            dictionary_definition=body.dictionary_definition,
            etymology=body.etymology,
            etymology_uncertain=body.etymology_uncertain,
            related_words=[item.model_dump() for item in body.related_words],
            example_sentences=[item.model_dump() for item in body.example_sentences],
            note=body.note,
        ),
        now,
    )
    if saved.outcome != "CREATED":
        response.status_code = status.HTTP_200_OK
    return VocabularySaveResult(
        outcome=saved.outcome, context_id=saved.context_id, vocabulary=_detail(saved.entry)
    )


@router.get("")
def list_words(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    status_: Annotated[
        VocabularyStatus | None, Query(alias="status", description="이 학습 상태의 단어만")
    ] = None,
    q: Annotated[
        str | None,
        Query(
            min_length=1,
            max_length=100,
            description="단어(term)나 기본형에 이 글자가 든 단어만(대소문자 무시)",
        ),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> VocabularyPage:
    """본인 단어장을 최근 저장순으로 limit개씩 돌려준다."""
    rows, total = service.list_words(
        session, user.id, status=status_, query=q, limit=limit, offset=offset
    )
    return VocabularyPage(items=[_read(word, count) for word, count in rows], total=total)


@router.get("/{vocabulary_id}", responses=NOT_FOUND)
def read_word(
    vocabulary_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> VocabularyDetail:
    """단어와 저장한 모든 문맥."""
    return _detail(service.get_word(session, user.id, vocabulary_id))


@router.patch(
    "/{vocabulary_id}",
    responses={
        **NOT_FOUND,
        413: {"model": ErrorDetail, "description": "메모가 글자 수 상한보다 김"},
    },
)
def update_word_note(
    vocabulary_id: uuid.UUID,
    body: VocabularyUpdate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> VocabularyDetail:
    """사용자 메모만 바꾼다(null이면 지운다). 분석 결과·학습 상태·문맥은 그대로다."""
    if len(body.note or "") > settings.vocabulary_max_chars:
        raise _too_large("note", settings.vocabulary_max_chars)
    return _detail(service.update_note(session, user.id, vocabulary_id, body.note))


@router.delete("/{vocabulary_id}", status_code=status.HTTP_204_NO_CONTENT, responses=NOT_FOUND)
def delete_word(
    vocabulary_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> None:
    """단어를 지운다. 문맥과 복습 기록도 함께 지워진다."""
    service.delete_word(session, user.id, vocabulary_id)


@router.delete(
    "/{vocabulary_id}/contexts/{context_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=NOT_FOUND,
)
def delete_word_context(
    vocabulary_id: uuid.UUID,
    context_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> None:
    """문맥 하나만 지운다. 마지막 문맥이어도 지우며 단어와 복습 일정은 남는다."""
    service.delete_context(session, user.id, vocabulary_id, context_id)


@reviews_router.get("/today")
def today_reviews(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    now: Annotated[datetime, Depends(get_now)],
) -> ReviewQueue:
    """복습 시각(next_review_at)이 지난 본인 단어를 오래된 순으로 돌려준다(PRD 2.6).

    하루 한도는 UTC 하루 누적이며 오늘 평가한 수만큼 줄어든다(backend/README.md "어휘와 복습").
    """
    queue = reviews.due_words(session, user.id, now, settings.review_daily_limit)
    return ReviewQueue(
        items=[_detail(entry) for entry in queue.entries],
        total_due=queue.total_due,
        limit=queue.limit,
        daily_limit=queue.limit,
        done_today=queue.done_today,
        limit_reached=queue.done_today >= queue.limit,
    )


@reviews_router.post("", status_code=status.HTTP_201_CREATED, responses=REVIEW_RESPONSES)
def record_review(
    body: ReviewCreate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    now: Annotated[datetime, Depends(get_now)],
) -> ReviewResult:
    """복습 평가를 기록하고 다음 복습 시각과 학습 상태를 바꾼다(PRD 2.6).

    평가 규칙은 backend/README.md "어휘와 복습"의 표를 따른다.
    """
    review, word = reviews.record_review(session, user.id, body.vocabulary_id, body.rating, now)
    count = len(service.contexts_of(session, [word.id])[word.id])
    return ReviewResult(review=ReviewRead.model_validate(review), vocabulary=_read(word, count))
