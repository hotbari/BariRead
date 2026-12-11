"""AI 호출 실패. 공급자 SDK의 예외와 원문 메시지는 이 예외로 바꿔 사용자에게 내보내지 않는다.

각 예외는 HTTP 상태, 오류 코드, 재시도 가능 여부, 사용자에게 보여 줄 문장(detail)을 갖는다.
생성자의 message는 로그용 내부 설명이며 응답에 넣지 않는다. 공급자가 토큰 사용량을 돌려준 뒤의
실패(거부, 검증 실패)는 usage를 담아 사용량 기록에 쓴다.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.ai.provider import TokenUsage


class AIError(Exception):
    status_code: int = 502
    code: str = "AI_ERROR"
    retryable: bool = False
    detail: str = "AI 분석 중 오류가 났다"

    def __init__(self, message: str, *, usage: TokenUsage | None = None) -> None:
        super().__init__(message)
        self.usage = usage


class AIInvalidResponseError(AIError):
    """응답이 스키마 검증을 통과하지 못했다(잘린 응답 포함)."""

    status_code = 502
    code = "AI_INVALID_RESPONSE"
    retryable = True
    detail = "AI 응답을 해석하지 못했다. 잠시 뒤 다시 시도해 달라"


class AIRefusedError(AIError):
    """모델이 요청을 거부했다(stop_reason refusal). 같은 입력으로 다시 시도해도 거부된다."""

    status_code = 422
    code = "AI_REFUSED"
    retryable = False
    detail = "이 텍스트는 AI가 분석하지 않았다. 다른 부분을 선택해 달라"


class AIUnavailableError(AIError):
    """공급자의 일시 오류(429, 5xx, 연결 실패)."""

    status_code = 503
    code = "AI_UNAVAILABLE"
    retryable = True
    detail = "AI 서비스를 일시적으로 쓸 수 없다. 잠시 뒤 다시 시도해 달라"

    def __init__(
        self,
        message: str,
        *,
        usage: TokenUsage | None = None,
        retry_after_seconds: int | None = None,
    ) -> None:
        super().__init__(message, usage=usage)
        self.retry_after_seconds = retry_after_seconds


class AITimeoutError(AIError):
    """공급자가 AI_TIMEOUT_SECONDS 안에 응답하지 않았다."""

    status_code = 504
    code = "AI_TIMEOUT"
    retryable = True
    detail = "AI 응답이 늦어 중단했다. 잠시 뒤 다시 시도해 달라"


class AIBusyError(AIError):
    """동시 AI 호출 상한(프로세스 전체 또는 사용자별)이 차서 공급자를 부르지 않고 거절했다."""

    status_code = 503
    code = "AI_BUSY"
    retryable = True
    detail = "지금은 AI 요청이 많아 처리하지 못했다. 잠시 뒤 다시 시도해 달라"

    def __init__(self, message: str, *, retry_after_seconds: int) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class AIProviderError(AIError):
    """다시 시도해도 낫지 않는 공급자 오류(잘못된 키·모델·요청 등 서버 설정 문제)."""

    status_code = 502
    code = "AI_PROVIDER_ERROR"
    retryable = False
    detail = "AI 서비스 호출에 실패했다"
