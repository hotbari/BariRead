from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.common import get_now
from app.auth import CurrentUser, get_current_user
from app.config import Settings, get_settings
from app.db import get_session
from app.schemas import (
    MissedWordRead,
    ReadingStats,
    StatsSummary,
    VocabularyStats,
    VocabularyStatusCounts,
    WeeklyReviewStats,
)
from app.services import stats as service

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get("/summary")
def read_summary(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    now: Annotated[datetime, Depends(get_now)],
) -> StatsSummary:
    """본인 학습 통계: 저장 단어 수·상태별 수, 이번 주(UTC 월요일 시작) 복습 수와 성공률(GOOD·EASY),
    독서 활동, 자주 틀리는 단어(AGAIN 횟수 상위). 정의는 backend/README.md "학습 통계"."""
    summary = service.summarize(session, user.id, now, settings.stats_missed_words_limit)
    reviews = summary.week_reviews
    return StatsSummary(
        as_of=now,
        vocabulary=VocabularyStats(
            total=summary.vocabulary_total,
            by_status=VocabularyStatusCounts(**summary.by_status),
        ),
        reviews_this_week=WeeklyReviewStats(
            week_start=summary.week_start,
            week_end=summary.week_end,
            review_count=reviews,
            success_count=summary.week_successes,
            success_rate=summary.week_successes / reviews if reviews else None,
        ),
        reading=ReadingStats(
            documents_read=summary.documents_read, session_count=summary.reading_sessions
        ),
        frequently_missed=[
            MissedWordRead(vocabulary_id=w.vocabulary_id, term=w.term, again_count=w.again_count)
            for w in summary.missed_words
        ],
    )
