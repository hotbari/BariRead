"""AI 공급자 어댑터의 공통 인터페이스.

서비스 계층은 AIRequest(시스템 프롬프트, 사용자 메시지, 출력 스키마)를 만들어 공급자에 넘기고,
스키마로 검증된 결과와 토큰 사용량(AIResult)을 받는다. 공급자는 실패를 app.ai.errors의 예외로만
알린다(SDK 예외를 밖으로 내보내지 않는다).
"""

from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, ValidationError

from app.ai.errors import AIInvalidResponseError

# AI 호출 종류. 사용량 기록(ai_usage.kind)과 캐시 키에 쓴다. translation은 선택 영역 번역,
# full_translation은 전체 번역의 문단 하나, personalized_examples는 저장 단어의 개인별 예문이다.
AIKind = Literal[
    "word_analysis",
    "sentence_analysis",
    "translation",
    "full_translation",
    "personalized_examples",
]


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0

    def __add__(self, other: "TokenUsage") -> "TokenUsage":
        return TokenUsage(
            self.input_tokens + other.input_tokens, self.output_tokens + other.output_tokens
        )


@dataclass(frozen=True)
class AIRequest:
    kind: AIKind
    system: str
    # 문서 텍스트를 구분자로 감싼 사용자 메시지(app/ai/prompts)
    user: str
    # 응답이 따라야 할 스키마. 공급자는 이 스키마로 검증한 인스턴스만 돌려준다.
    output_schema: type[BaseModel]
    max_tokens: int


@dataclass(frozen=True)
class AIResult:
    output: BaseModel
    usage: TokenUsage


class AIProvider(Protocol):
    # 사용량 기록과 캐시 키에 남기는 모델 이름
    model: str

    def generate(self, request: AIRequest) -> AIResult:
        """request.output_schema로 검증한 결과를 돌려준다. 실패는 app.ai.errors.AIError."""
        ...


def parse_output(schema: type[BaseModel], raw: str, usage: TokenUsage) -> BaseModel:
    """공급자가 돌려준 JSON 문자열을 스키마로 검증한다. 맞지 않으면 AIInvalidResponseError."""
    try:
        return schema.model_validate_json(raw)
    except ValidationError as exc:
        # 검증 메시지에는 응답 내용 일부가 들어가므로 오류 개수만 남긴다.
        raise AIInvalidResponseError(
            f"응답이 스키마와 맞지 않는다(오류 {exc.error_count()}개)", usage=usage
        ) from None
