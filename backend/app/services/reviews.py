"""어휘 복습(PRD 2.6): 오늘의 복습 목록과 평가 기록. 일정 계산은 app/services/spaced_repetition.py.

- 복습할 단어는 next_review_at이 지금 이전인 본인 단어다. 시각(now)은 API가 주입한다.
- 하루 한도(daily_review_limit)는 UTC 하루(00:00 ~ 다음 날 00:00) 누적이다. 오늘 평가한 수만큼
  목록이 줄고, 평가 요청은 한도로 막지 않는다(이미 화면에 있던 카드의 평가가 실패하면 안 된다).
- 평가는 단어 행을 잠근 뒤 아직 복습 시각 전이면 409로 거절한다. 평가가 next_review_at을 미래로
  옮기므로 같은 단어를 동시에 두 번 평가하거나 응답을 못 받고 다시 보내도 일정은 한 번만 넘어간다.

모든 조회·수정은 인증된 사용자의 user_id로 직접 거른다(RLS에 기대지 않는다, backend/README.md).
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import ConflictError, NotFoundError
from app.models import UserPreference, Vocabulary, VocabularyReview
from app.services.spaced_repetition import Rating, next_schedule
from app.services.vocabulary import Entry, contexts_of


@dataclass(frozen=True)
class Queue:
    entries: list[Entry]
    total_due: int
    limit: int
    done_today: int


def day_bounds(now: datetime) -> tuple[datetime, datetime]:
    """now가 든 UTC 하루(00:00 ~ 다음 날 00:00, 끝은 포함하지 않음)."""
    start = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


def due_words(session: Session, user_id: uuid.UUID, now: datetime, default_limit: int) -> Queue:
    """복습 시각이 지난 본인 단어를 오래된 순으로, 하루 한도에서 오늘 평가한 수를 뺀 만큼까지."""
    limit = (
        session.scalar(
            select(UserPreference.daily_review_limit).where(UserPreference.user_id == user_id)
        )
        or default_limit
    )
    day_start, day_end = day_bounds(now)
    done_today = (
        session.scalar(
            select(func.count())
            .select_from(VocabularyReview)
            .join(Vocabulary, Vocabulary.id == VocabularyReview.vocabulary_id)
            .where(
                Vocabulary.user_id == user_id,
                VocabularyReview.reviewed_at >= day_start,
                VocabularyReview.reviewed_at < day_end,
            )
        )
        or 0
    )
    due = (Vocabulary.user_id == user_id, Vocabulary.next_review_at <= now)
    total = session.scalar(select(func.count()).select_from(Vocabulary).where(*due)) or 0
    words = list(
        session.scalars(
            select(Vocabulary)
            .where(*due)
            .order_by(Vocabulary.next_review_at, Vocabulary.created_at, Vocabulary.id)
            .limit(max(limit - done_today, 0))
        )
    )
    contexts = contexts_of(session, [word.id for word in words])
    return Queue([Entry(word, contexts[word.id]) for word in words], total, limit, done_today)


def record_review(
    session: Session, user_id: uuid.UUID, vocabulary_id: uuid.UUID, rating: Rating, now: datetime
) -> tuple[VocabularyReview, Vocabulary]:
    word = session.scalar(
        select(Vocabulary)
        .where(Vocabulary.id == vocabulary_id, Vocabulary.user_id == user_id)
        .with_for_update()
    )
    if word is None:
        raise NotFoundError("단어를 찾을 수 없다")
    if word.next_review_at > now:
        raise ConflictError("아직 복습할 때가 아닌 단어다(next_review_at 이후에 평가한다)")

    schedule = next_schedule(word.review_step, word.status, rating, now)
    review = VocabularyReview(
        vocabulary_id=word.id,
        rating=rating,
        reviewed_at=now,
        next_review_at=schedule.next_review_at,
        interval_days=schedule.interval_days,
    )
    session.add(review)
    word.review_step = schedule.step
    word.status = schedule.status
    word.next_review_at = schedule.next_review_at
    session.commit()
    return review, word
