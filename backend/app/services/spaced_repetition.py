"""간격 반복 복습 일정(PRD 2.6). DB를 모르는 순수 계산이며 규칙은 backend/README.md의 표와 같다.

- 단계별 간격은 INTERVAL_DAYS(1·3·7·14·30일)이고 단어는 지금 기다리는 간격의 단계 번호
  (vocabulary.review_step, 0부터)를 가진다. 저장하면 0단계이며 첫 복습은 다음 날이다.
- 평가: AGAIN은 0단계로, HARD는 같은 단계, GOOD은 한 단계 위, EASY는 두 단계 위. 다음 복습일은 평가
  시각 + 새 단계의 간격이다.
- 학습 상태: 첫 복습 뒤 NEW → LEARNING. 마지막 단계를 넘어서면 MASTERED가 되고 마지막 단계(30일
  간격)에 머문다. MASTERED 단어도 AGAIN이면 0단계·LEARNING으로 돌아간다.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

Rating = Literal["AGAIN", "HARD", "GOOD", "EASY"]
Status = Literal["NEW", "LEARNING", "MASTERED"]

INTERVAL_DAYS = (1, 3, 7, 14, 30)
LAST_STEP = len(INTERVAL_DAYS) - 1
# AGAIN을 뺀 평가가 올리는 단계 수
STEP_UP: dict[Rating, int] = {"HARD": 0, "GOOD": 1, "EASY": 2}


@dataclass(frozen=True)
class Schedule:
    step: int
    status: Status
    interval_days: int
    next_review_at: datetime


def first_review_at(saved_at: datetime) -> datetime:
    """저장한 단어의 첫 복습일(0단계 간격 뒤)."""
    return saved_at + timedelta(days=INTERVAL_DAYS[0])


def next_schedule(step: int, status: Status, rating: Rating, reviewed_at: datetime) -> Schedule:
    """step 단계·status 상태의 단어를 reviewed_at에 rating으로 평가한 뒤의 일정."""
    if rating == "AGAIN":
        new_step, new_status = 0, "LEARNING"
    elif step + STEP_UP[rating] > LAST_STEP:
        new_step, new_status = LAST_STEP, "MASTERED"
    else:
        new_step = step + STEP_UP[rating]
        new_status = "MASTERED" if status == "MASTERED" else "LEARNING"
    interval = INTERVAL_DAYS[new_step]
    return Schedule(
        step=new_step,
        status=new_status,
        interval_days=interval,
        next_review_at=reviewed_at + timedelta(days=interval),
    )
