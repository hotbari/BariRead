"""학습 통계(PRD 2.7 개인화·통계, Week 5 학습 통계). 새 테이블 없이 기존 행을 집계한다.

- 저장 단어: 본인 vocabulary 행 수와 학습 상태(NEW·LEARNING·MASTERED)별 수.
- 이번 주 복습: 주는 UTC 월요일 00:00부터 다음 월요일 00:00 전까지다. 그 사이의 reviewed_at을 가진
  평가 수와 성공(GOOD·EASY) 수. 성공률은 성공 수 / 평가 수이며 평가가 없으면 None이다.
- 독서 활동: 본인 reading_sessions 행 수와 그 세션들의 서로 다른 문서 수(지금까지 전체).
- 자주 틀리는 단어: 지금까지 AGAIN 평가가 한 번 이상인 본인 단어를 AGAIN 횟수가 많은 순으로 limit개.
  횟수가 같으면 단어(term), id 순이다.

vocabulary_reviews에는 user_id가 없으므로 vocabulary를 거쳐 거른다. 단어·문서를 지우면 그 복습 기록·
독서 세션도 FK(ON DELETE CASCADE)로 지워지므로 통계에서도 빠진다. 시각(now)은 API가 주입한다.
모든 조회는 인증된 사용자의 user_id로 직접 거른다(RLS에 기대지 않는다, backend/README.md).
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import VOCABULARY_STATUSES, ReadingSession, Vocabulary, VocabularyReview

SUCCESS_RATINGS = ("GOOD", "EASY")


@dataclass(frozen=True)
class MissedWord:
    vocabulary_id: uuid.UUID
    term: str
    again_count: int


@dataclass(frozen=True)
class Summary:
    vocabulary_total: int
    by_status: dict[str, int]
    week_start: datetime
    week_end: datetime
    week_reviews: int
    week_successes: int
    documents_read: int
    reading_sessions: int
    missed_words: list[MissedWord]


def week_bounds(now: datetime) -> tuple[datetime, datetime]:
    """now가 든 주(UTC 월요일 00:00 ~ 다음 월요일 00:00, 끝은 포함하지 않음)."""
    day = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    start = day - timedelta(days=day.weekday())
    return start, start + timedelta(days=7)


def summarize(session: Session, user_id: uuid.UUID, now: datetime, missed_limit: int) -> Summary:
    counts = dict(
        session.execute(
            select(Vocabulary.status, func.count())
            .where(Vocabulary.user_id == user_id)
            .group_by(Vocabulary.status)
        ).all()
    )
    by_status = {status: counts.get(status, 0) for status in VOCABULARY_STATUSES}

    week_start, week_end = week_bounds(now)
    week_reviews, week_successes = session.execute(
        select(
            func.count(),
            func.count().filter(VocabularyReview.rating.in_(SUCCESS_RATINGS)),
        )
        .join(Vocabulary, Vocabulary.id == VocabularyReview.vocabulary_id)
        .where(
            Vocabulary.user_id == user_id,
            VocabularyReview.reviewed_at >= week_start,
            VocabularyReview.reviewed_at < week_end,
        )
    ).one()

    reading_sessions, documents_read = session.execute(
        select(func.count(), func.count(ReadingSession.document_id.distinct())).where(
            ReadingSession.user_id == user_id
        )
    ).one()

    again_count = func.count().label("again_count")
    missed = session.execute(
        select(Vocabulary.id, Vocabulary.term, again_count)
        .join(VocabularyReview, VocabularyReview.vocabulary_id == Vocabulary.id)
        .where(Vocabulary.user_id == user_id, VocabularyReview.rating == "AGAIN")
        .group_by(Vocabulary.id, Vocabulary.term)
        .order_by(again_count.desc(), Vocabulary.term, Vocabulary.id)
        .limit(missed_limit)
    ).all()

    return Summary(
        vocabulary_total=sum(by_status.values()),
        by_status=by_status,
        week_start=week_start,
        week_end=week_end,
        week_reviews=week_reviews,
        week_successes=week_successes,
        documents_read=documents_read,
        reading_sessions=reading_sessions,
        missed_words=[MissedWord(*row) for row in missed],
    )
