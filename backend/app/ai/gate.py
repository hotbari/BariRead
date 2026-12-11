"""프로세스 안의 동시 AI 호출 상한(프로세스 전체와 사용자별).

공급자 호출은 끝날 때까지 스레드 하나(동기 엔드포인트의 스레드 풀 또는 전체 번역 작업의 스레드)를
붙잡는다. 상한이 없으면 느린 공급자 앞에 요청이 쌓여 스레드 풀이 고갈되고 AI와 무관한 API까지
멈춘다. 그래서 동시 호출 수를 프로세스 전체(max_total)와 사용자 한 명(max_per_user)으로 센다.

- API 요청은 자리가 없으면 기다리지 않고 AIBusyError(503 AI_BUSY, Retry-After)로 바로 거절한다.
- 전체 번역 작업(백그라운드)은 자리가 날 때까지 wait_seconds만큼 기다린다.

상한은 프로세스마다 따로 센다(uvicorn 워커를 여러 개 띄우면 워커 수만큼 곱해진다).
"""

import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from app.ai.errors import AIBusyError

# AI_BUSY 응답의 Retry-After(초). 호출 하나가 보통 몇 초 안에 끝나므로 짧게 둔다.
BUSY_RETRY_AFTER_SECONDS = 2


class AIGate:
    def __init__(self, max_total: int, max_per_user: int) -> None:
        self.max_total = max_total
        self.max_per_user = max_per_user
        self._condition = threading.Condition()
        self._total = 0
        self._per_user: dict[uuid.UUID, int] = {}

    def _has_room(self, user_id: uuid.UUID) -> bool:
        return self._total < self.max_total and self._per_user.get(user_id, 0) < self.max_per_user

    @contextmanager
    def slot(self, user_id: uuid.UUID, *, wait_seconds: float = 0) -> Iterator[None]:
        """호출 자리 하나를 잡는다. wait_seconds 안에 자리가 나지 않으면 AIBusyError."""
        with self._condition:
            if not self._condition.wait_for(lambda: self._has_room(user_id), wait_seconds):
                raise AIBusyError(
                    "동시 AI 호출 상한 초과", retry_after_seconds=BUSY_RETRY_AFTER_SECONDS
                )
            self._total += 1
            self._per_user[user_id] = self._per_user.get(user_id, 0) + 1
        try:
            yield
        finally:
            with self._condition:
                self._total -= 1
                remaining = self._per_user[user_id] - 1
                if remaining:
                    self._per_user[user_id] = remaining
                else:
                    del self._per_user[user_id]
                self._condition.notify_all()
