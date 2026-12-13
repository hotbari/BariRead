"""어휘 저장·단어장·문맥 축적(PRD 2.5).

저장 요청 하나의 순서(AI를 부르지 않는다):
1. 단어 분석과 같은 검사로 본인 문서의 세그먼트와 선택 위치를 확인하고(없거나 남의 것 404,
   READY가 아니면 409, 위치의 텍스트가 다르거나 한 단어가 아니면 422) 원문 문장을 서버가
   만든다(app/services/ai.py selection_context). 클라이언트가 보낸 문장은 받지 않는다.
2. 기본형을 정규화한 값(normalize_lemma)으로 단어 행을 INSERT … ON CONFLICT DO NOTHING으로
   만든다. 이미 있으면 그 행을 잠근다. (user_id, normalized_lemma) UNIQUE라서 같은 단어를 동시에
   저장해도 행은 하나다. 이미 있는 단어의 분석 결과·메모는 바꾸지 않는다(처음 저장한 값을 유지).
3. 문맥을 (vocabulary_id, segment_id, start_offset) UNIQUE에 기대어 넣는다. 같은 위치를 다시
   저장하면 새 행 없이 ALREADY_SAVED다.

모든 조회·수정은 인증된 사용자의 user_id로 직접 거른다(RLS에 기대지 않는다, backend/README.md).
단어를 지우면 문맥·복습 기록은 FK(ON DELETE CASCADE)로 함께 지워진다. 문맥 하나를 지우면 그 문맥만
지워지며, 마지막 문맥이어도 단어는 남는다(문서를 지워 문맥이 없어진 단어와 같다).
"""

import unicodedata
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.errors import ConflictError, FieldValueError, NotFoundError
from app.models import Vocabulary, VocabularyContext
from app.services.ai import Selection, selection_context
from app.services.spaced_repetition import first_review_at

Outcome = Literal["CREATED", "CONTEXT_ADDED", "ALREADY_SAVED"]


@dataclass(frozen=True)
class WordEntry:
    """저장할 단어 분석 결과와 메모."""

    lemma: str
    part_of_speech: str | None
    contextual_meaning: str | None
    dictionary_definition: str | None
    etymology: str | None
    etymology_uncertain: bool
    related_words: list[dict[str, Any]]
    example_sentences: list[dict[str, Any]]
    note: str | None


@dataclass(frozen=True)
class Entry:
    """단어 행과 그 문맥(저장한 순서)."""

    vocabulary: Vocabulary
    contexts: list[VocabularyContext]


@dataclass(frozen=True)
class Saved:
    outcome: Outcome
    context_id: uuid.UUID
    entry: Entry


def normalize_lemma(lemma: str) -> str:
    """중복 판단 키. NFC 정규화 → 앞뒤 공백 제거 → 소문자(str.lower)."""
    return unicodedata.normalize("NFC", lemma).strip().lower()


def contexts_of(
    session: Session, ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[VocabularyContext]]:
    """단어 id별 문맥 목록(저장한 순서)."""
    grouped: dict[uuid.UUID, list[VocabularyContext]] = {id_: [] for id_ in ids}
    if ids:
        rows = session.scalars(
            select(VocabularyContext)
            .where(VocabularyContext.vocabulary_id.in_(ids))
            .order_by(VocabularyContext.created_at, VocabularyContext.id)
        )
        for context in rows:
            grouped[context.vocabulary_id].append(context)
    return grouped


def save_word(
    session: Session, user_id: uuid.UUID, selection: Selection, word: WordEntry, now: datetime
) -> Saved:
    term, context = selection_context(session, user_id, "word_analysis", selection)
    normalized = normalize_lemma(word.lemma)
    if not normalized:
        raise FieldValueError("lemma", "기본형이 비어 있다", word.lemma)

    vocabulary_id = session.scalar(
        insert(Vocabulary)
        .values(
            user_id=user_id,
            term=term,
            lemma=word.lemma.strip(),
            normalized_lemma=normalized,
            part_of_speech=word.part_of_speech,
            definition=word.dictionary_definition,
            etymology=word.etymology,
            etymology_uncertain=word.etymology_uncertain,
            related_words=word.related_words,
            example_sentences=word.example_sentences,
            note=word.note,
            status="NEW",
            review_step=0,
            next_review_at=first_review_at(now),
        )
        .on_conflict_do_nothing(constraint="uq_vocabulary_user_normalized_lemma")
        .returning(Vocabulary.id)
    )
    created = vocabulary_id is not None
    if not created:
        # 같은 단어를 먼저 저장한 트랜잭션은 위 INSERT가 기다린 뒤 커밋되었으므로 여기서 보인다.
        # 문맥을 넣는 동안 지워지지 않게 잠근다.
        vocabulary_id = session.scalar(
            select(Vocabulary.id)
            .where(Vocabulary.user_id == user_id, Vocabulary.normalized_lemma == normalized)
            .with_for_update()
        )
        if vocabulary_id is None:
            raise ConflictError("저장하는 사이에 단어가 삭제되었다. 다시 시도해 달라")

    context_id = session.scalar(
        insert(VocabularyContext)
        .values(
            vocabulary_id=vocabulary_id,
            document_id=selection.document_id,
            segment_id=selection.segment_id,
            start_offset=selection.start_offset,
            end_offset=selection.end_offset,
            original_sentence=context.sentence,
            contextual_meaning=word.contextual_meaning,
        )
        .on_conflict_do_nothing(constraint="uq_vocabulary_contexts_position")
        .returning(VocabularyContext.id)
    )
    if context_id is not None:
        outcome: Outcome = "CREATED" if created else "CONTEXT_ADDED"
    else:
        outcome = "ALREADY_SAVED"
        context_id = session.scalar(
            select(VocabularyContext.id).where(
                VocabularyContext.vocabulary_id == vocabulary_id,
                VocabularyContext.segment_id == selection.segment_id,
                VocabularyContext.start_offset == selection.start_offset,
            )
        )
    session.commit()
    assert context_id is not None and vocabulary_id is not None
    return Saved(
        outcome=outcome, context_id=context_id, entry=get_word(session, user_id, vocabulary_id)
    )


def list_words(
    session: Session,
    user_id: uuid.UUID,
    *,
    status: str | None,
    query: str | None,
    limit: int,
    offset: int,
) -> tuple[list[tuple[Vocabulary, int]], int]:
    """본인 단어를 최근 저장순으로. (단어, 문맥 수) 목록과 필터에 맞는 전체 수."""
    conditions = [Vocabulary.user_id == user_id]
    if status is not None:
        conditions.append(Vocabulary.status == status)
    if query:
        conditions.append(
            or_(
                func.lower(Vocabulary.term).contains(query.lower(), autoescape=True),
                Vocabulary.normalized_lemma.contains(normalize_lemma(query), autoescape=True),
            )
        )
    total = session.scalar(select(func.count()).select_from(Vocabulary).where(*conditions)) or 0
    context_count = (
        select(func.count())
        .where(VocabularyContext.vocabulary_id == Vocabulary.id)
        .correlate(Vocabulary)
        .scalar_subquery()
    )
    rows = session.execute(
        select(Vocabulary, context_count)
        .where(*conditions)
        .order_by(Vocabulary.created_at.desc(), Vocabulary.id)
        .limit(limit)
        .offset(offset)
    ).all()
    return [(row[0], row[1]) for row in rows], total


def get_word(session: Session, user_id: uuid.UUID, vocabulary_id: uuid.UUID) -> Entry:
    vocabulary = session.scalar(
        select(Vocabulary).where(Vocabulary.id == vocabulary_id, Vocabulary.user_id == user_id)
    )
    if vocabulary is None:
        raise NotFoundError("단어를 찾을 수 없다")
    return Entry(vocabulary, contexts_of(session, [vocabulary.id])[vocabulary.id])


def delete_word(session: Session, user_id: uuid.UUID, vocabulary_id: uuid.UUID) -> None:
    deleted = session.scalar(
        delete(Vocabulary)
        .where(Vocabulary.id == vocabulary_id, Vocabulary.user_id == user_id)
        .returning(Vocabulary.id)
    )
    if deleted is None:
        raise NotFoundError("단어를 찾을 수 없다")
    session.commit()


def update_note(
    session: Session, user_id: uuid.UUID, vocabulary_id: uuid.UUID, note: str | None
) -> Entry:
    updated = session.scalar(
        update(Vocabulary)
        .where(Vocabulary.id == vocabulary_id, Vocabulary.user_id == user_id)
        .values(note=note)
        .returning(Vocabulary.id)
    )
    if updated is None:
        raise NotFoundError("단어를 찾을 수 없다")
    session.commit()
    return get_word(session, user_id, vocabulary_id)


def delete_context(
    session: Session, user_id: uuid.UUID, vocabulary_id: uuid.UUID, context_id: uuid.UUID
) -> None:
    deleted = session.scalar(
        delete(VocabularyContext)
        .where(
            VocabularyContext.id == context_id,
            VocabularyContext.vocabulary_id == vocabulary_id,
            VocabularyContext.vocabulary_id.in_(
                select(Vocabulary.id).where(Vocabulary.user_id == user_id)
            ),
        )
        .returning(VocabularyContext.id)
    )
    if deleted is None:
        raise NotFoundError("문맥을 찾을 수 없다")
    session.commit()
