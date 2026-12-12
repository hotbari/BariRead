"""간격 반복 일정 계산(PRD 2.6, backend/README.md "어휘와 복습"의 표)을 시각을 고정해 검증한다."""

from datetime import UTC, datetime, timedelta

import pytest

from app.services.spaced_repetition import (
    INTERVAL_DAYS,
    Rating,
    Status,
    first_review_at,
    next_schedule,
)

NOW = datetime(2026, 12, 13, 9, 30, tzinfo=UTC)


def test_intervals_follow_prd() -> None:
    assert INTERVAL_DAYS == (1, 3, 7, 14, 30)


def test_first_review_is_next_day() -> None:
    assert first_review_at(NOW) == NOW + timedelta(days=1)


def test_good_every_time_walks_through_every_interval_then_masters() -> None:
    step, status = 0, "NEW"
    seen = []
    for _ in range(5):
        schedule = next_schedule(step, status, "GOOD", NOW)
        step, status = schedule.step, schedule.status
        seen.append((schedule.interval_days, schedule.status))
    # 첫 복습(다음 날) 뒤 3·7·14·30일, 30일 단계를 넘으면 숙달
    assert seen == [
        (3, "LEARNING"),
        (7, "LEARNING"),
        (14, "LEARNING"),
        (30, "LEARNING"),
        (30, "MASTERED"),
    ]


@pytest.mark.parametrize(
    ("step", "status", "rating", "expected"),
    [
        # AGAIN: 처음 단계로, 학습 중
        (0, "NEW", "AGAIN", (0, "LEARNING", 1)),
        (3, "LEARNING", "AGAIN", (0, "LEARNING", 1)),
        (4, "MASTERED", "AGAIN", (0, "LEARNING", 1)),
        # HARD: 같은 단계
        (0, "NEW", "HARD", (0, "LEARNING", 1)),
        (2, "LEARNING", "HARD", (2, "LEARNING", 7)),
        (4, "MASTERED", "HARD", (4, "MASTERED", 30)),
        # GOOD: 한 단계 위
        (0, "NEW", "GOOD", (1, "LEARNING", 3)),
        (3, "LEARNING", "GOOD", (4, "LEARNING", 30)),
        (4, "LEARNING", "GOOD", (4, "MASTERED", 30)),
        # EASY: 두 단계 위, 마지막 단계를 넘으면 숙달
        (0, "NEW", "EASY", (2, "LEARNING", 7)),
        (2, "LEARNING", "EASY", (4, "LEARNING", 30)),
        (3, "LEARNING", "EASY", (4, "MASTERED", 30)),
        (4, "MASTERED", "EASY", (4, "MASTERED", 30)),
    ],
)
def test_rating_rules(
    step: int, status: Status, rating: Rating, expected: tuple[int, str, int]
) -> None:
    schedule = next_schedule(step, status, rating, NOW)
    assert (schedule.step, schedule.status, schedule.interval_days) == expected
    assert schedule.next_review_at == NOW + timedelta(days=expected[2])
