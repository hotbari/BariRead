"""결정론적 가짜 공급자(AI_PROVIDER=fake).

테스트와 키 없는 로컬 통합 확인용이며 네트워크를 쓰지 않는다.

- 같은 요청(시스템 프롬프트·사용자 메시지)에는 항상 같은 결과를 돌려준다. 내용은 요청 해시로 만든
  표시용 문장이다.
- 받은 요청을 calls에 쌓아 호출 횟수와 내용을 확인할 수 있다.
- queue()로 다음 호출의 결과를 정할 수 있다. AIError를 넣으면 그 예외를, 문자열을 넣으면 그것을
  공급자 응답(JSON)으로 보고 실제 공급자와 같은 검증을 거친다.
"""

import hashlib
import json
import re
import threading
from collections import deque
from collections.abc import Callable

from pydantic import BaseModel

from app.ai.errors import AIError
from app.ai.prompts import (
    BatchTranslationOutput,
    PersonalizedExamples,
    SentenceAnalysis,
    TranslationOutput,
    WordAnalysis,
)
from app.ai.provider import AIRequest, AIResult, TokenUsage, parse_output

FAKE_MODEL = "fake"


def _word(tag: str) -> dict[str, object]:
    return {
        "lemma": f"lemma-{tag}",
        "part_of_speech": "명사",
        "contextual_meaning": f"가짜 문맥 의미 {tag}",
        "dictionary_definition": f"fake definition {tag}",
        "etymology": None,
        "etymology_uncertain": True,
        "related_words": [{"word": f"related-{tag}", "relation": "파생어"}],
        "example_sentences": [
            {"category": "general", "sentence": f"General {tag}.", "translation": "일반 예문"},
            {"category": "academic", "sentence": f"Academic {tag}.", "translation": "학술 예문"},
        ],
        "similar_words": [{"word": f"similar-{tag}", "difference": "가짜 차이"}],
    }


def _sentence(tag: str) -> dict[str, object]:
    return {
        "translation": f"가짜 번역 {tag}",
        "structure": "주어 + 동사",
        "key_grammar": [{"point": "현재 시제", "explanation": f"가짜 문법 {tag}"}],
        "key_vocabulary": [{"term": f"term-{tag}", "meaning": "가짜 의미"}],
        "contextual_meaning": f"가짜 문맥 의미 {tag}",
        "similar_expressions": [{"expression": f"expression-{tag}", "explanation": "가짜 설명"}],
    }


def _translation(tag: str) -> dict[str, object]:
    return {
        "translation": f"가짜 번역 {tag}",
        "terms": [{"term": f"term-{tag}", "translation": "가짜 용어", "explanation": "가짜 설명"}],
    }


def _personalized(tag: str) -> dict[str, object]:
    return {
        "examples": [
            {"sentence": f"Fake example {index} {tag}.", "translation": f"가짜 예문 {index} {tag}"}
            for index in range(1, 4)
        ]
    }


def _batch(tag: str, user: str) -> dict[str, object]:
    # 요청 메시지의 <paragraph index="N">마다 번역 하나를 돌려준다.
    numbers = [int(number) for number in re.findall(r'<paragraph index="(\d+)"[^>]*>', user)]
    return {"translations": [{"index": n, "translation": f"가짜 번역 {tag}-{n}"} for n in numbers]}


# 출력 스키마별 가짜 응답. 새 호출 종류를 더하면 여기에도 하나 더한다.
RESPONSES: dict[type[BaseModel], Callable[[str], dict[str, object]]] = {
    WordAnalysis: _word,
    SentenceAnalysis: _sentence,
    TranslationOutput: _translation,
    PersonalizedExamples: _personalized,
}


class FakeProvider:
    model = FAKE_MODEL

    def __init__(self) -> None:
        self.calls: list[AIRequest] = []
        self._outcomes: deque[AIError | str] = deque()
        self._lock = threading.Lock()

    def queue(self, *outcomes: AIError | str) -> None:
        with self._lock:
            self._outcomes.extend(outcomes)

    def generate(self, request: AIRequest) -> AIResult:
        with self._lock:
            self.calls.append(request)
            outcome = self._outcomes.popleft() if self._outcomes else None
        if isinstance(outcome, AIError):
            raise outcome
        digest = hashlib.sha256(f"{request.system}\n{request.user}".encode()).hexdigest()
        if outcome is not None:
            raw = outcome
        elif request.output_schema is BatchTranslationOutput:
            raw = json.dumps(_batch(digest[:8], request.user))
        else:
            raw = json.dumps(RESPONSES[request.output_schema](digest[:8]))
        usage = TokenUsage(
            input_tokens=(len(request.system) + len(request.user)) // 4,
            output_tokens=len(raw) // 4,
        )
        return AIResult(parse_output(request.output_schema, raw, usage), usage)
