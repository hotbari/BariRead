"""Anthropic Messages API 공급자(기본).

구조화 출력(output_config.format, JSON 스키마)으로 응답 형식을 강제하고, 그래도 받은 JSON을 같은
Pydantic 스키마로 다시 검증한다. 도구는 주지 않는다. 로그에는 키·프롬프트·본문·응답 내용을 남기지
않고 종류·상태 코드·request id만 남긴다.
"""

import logging
from typing import Literal

import anthropic
import httpx2

from app.ai.errors import (
    AIInvalidResponseError,
    AIProviderError,
    AIRefusedError,
    AITimeoutError,
    AIUnavailableError,
)
from app.ai.provider import AIRequest, AIResult, TokenUsage, parse_output

logger = logging.getLogger(__name__)
# SDK의 DEBUG 로그는 요청 본문(프롬프트·문서 텍스트)을 그대로 남긴다. 앱 로그 수준을 DEBUG로 두어도
# 남지 않게 SDK 로거는 WARNING 이상만 낸다.
logging.getLogger("anthropic").setLevel(logging.WARNING)

Effort = Literal["low", "medium", "high", "xhigh", "max"]

# SDK가 연결 실패·408·409·429·5xx를 자동으로 다시 시도하는 횟수. 사용자가 응답을 기다리는
# 요청이므로 한 번만 다시 시도한다(최악의 대기 시간은 대략 AI_TIMEOUT_SECONDS의 두 배).
MAX_RETRIES = 1
# 일시 오류로 보는 상태 코드(SDK의 재시도 대상과 같다). 나머지 4xx는 설정·요청 문제다.
TRANSIENT_STATUS = {408, 409, 429}


def _retry_after_seconds(response: httpx2.Response) -> int | None:
    value = response.headers.get("retry-after", "")
    return int(value) if value.isdigit() else None


class AnthropicProvider:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        effort: Effort,
        timeout_seconds: float,
        max_retries: int = MAX_RETRIES,
        http_client: httpx2.Client | None = None,
    ) -> None:
        self.model = model
        self._effort = effort
        # 인증 정보는 서버 설정의 키만 쓴다(환경의 다른 자격 증명을 찾지 않게 명시한다).
        self._client = anthropic.Anthropic(
            api_key=api_key,
            timeout=timeout_seconds,
            max_retries=max_retries,
            http_client=http_client,
        )

    def generate(self, request: AIRequest) -> AIResult:
        try:
            message = self._client.messages.create(
                model=self.model,
                max_tokens=request.max_tokens,
                system=request.system,
                messages=[{"role": "user", "content": request.user}],
                output_config={
                    "effort": self._effort,
                    "format": {
                        "type": "json_schema",
                        "schema": anthropic.transform_schema(request.output_schema),
                    },
                },
            )
        except anthropic.APITimeoutError as exc:
            logger.warning("AI 호출 시간 초과: kind=%s", request.kind)
            raise AITimeoutError("공급자 응답 시간 초과") from exc
        except anthropic.APIConnectionError as exc:
            logger.warning("AI 공급자 연결 실패: kind=%s", request.kind)
            raise AIUnavailableError("공급자 연결 실패") from exc
        except anthropic.APIStatusError as exc:
            logger.warning(
                "AI 공급자 오류: kind=%s status=%s request_id=%s",
                request.kind,
                exc.status_code,
                exc.request_id,
            )
            if exc.status_code in TRANSIENT_STATUS or exc.status_code >= 500:
                raise AIUnavailableError(
                    f"공급자 일시 오류 {exc.status_code}",
                    retry_after_seconds=_retry_after_seconds(exc.response),
                ) from exc
            raise AIProviderError(f"공급자 오류 {exc.status_code}") from exc

        usage = TokenUsage(message.usage.input_tokens, message.usage.output_tokens)
        if message.stop_reason == "refusal":
            category = message.stop_details.category if message.stop_details else None
            logger.info("AI 거부: kind=%s category=%s id=%s", request.kind, category, message.id)
            raise AIRefusedError("모델이 요청을 거부했다", usage=usage)
        if message.stop_reason != "end_turn":
            # max_tokens 등으로 잘린 JSON은 검증 실패와 같게 다룬다.
            logger.warning(
                "AI 응답이 끝나지 않음: kind=%s stop_reason=%s id=%s",
                request.kind,
                message.stop_reason,
                message.id,
            )
            raise AIInvalidResponseError(f"stop_reason={message.stop_reason}", usage=usage)
        text = next((block.text for block in message.content if block.type == "text"), None)
        if text is None:
            raise AIInvalidResponseError("텍스트 응답이 없다", usage=usage)
        return AIResult(parse_output(request.output_schema, text, usage), usage)
