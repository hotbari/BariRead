"""번역 프롬프트와 출력 스키마(PRD 2.4 전체 번역, 6.4 번역 요청, 9.3 AI 품질).

선택 영역 번역(TRANSLATION_PROMPT)과 전체 번역의 문단 번역(PARAGRAPH_TRANSLATION_PROMPT)은 같은
시스템 프롬프트와 출력 스키마를 쓰고 종류와 사용자 메시지만 다르다. 원문은 서버가 따로 돌려주므로
모델은 번역문과 용어 설명만 만든다(응답에서 원문을 번역문으로 바꿔 쓰지 않는다, PRD 12장 원칙 1).
문서 텍스트는 단어·문장 분석과 같은 규칙(app/ai/prompts/common.py)으로 신뢰할 수 없는 입력으로
다룬다.
"""

from html import escape

from pydantic import BaseModel, Field

from app.ai.context import AnalysisContext
from app.ai.prompts.common import OUTPUT_MODEL_CONFIG, UNTRUSTED_INPUT_RULES, PromptSpec
from app.ai.provider import AIRequest


class TermNote(BaseModel):
    model_config = OUTPUT_MODEL_CONFIG

    term: str = Field(description="원문에 쓰인 그대로의 전문 용어")
    translation: str = Field(description="번역문에 쓴 목표 언어 용어")
    explanation: str = Field(description="짧은 용어 설명. 목표 언어")


class TranslationOutput(BaseModel):
    model_config = OUTPUT_MODEL_CONFIG

    translation: str = Field(
        description="선택 텍스트만의 목표 언어 번역. 전문 용어는 번역어 뒤 괄호에 원문 표기를 둔다"
    )
    terms: list[TermNote] = Field(description="번역한 텍스트의 전문 용어 설명. 없으면 빈 배열")


SYSTEM_PROMPT = f"""\
You are a translator inside a reading app. A learner is reading a document in its original \
language and asked for a translation of part of it. The app shows the original text next to your \
translation, so only translate: do not summarize, comment on, or rewrite the original.

Return:
- translation: a faithful, natural translation of exactly the text in <selected_text> into the \
target language. The surrounding sentences in <document_excerpt> are context for meaning and \
terminology only; do not translate them. Keep the meaning, tone and order of the original, and do \
not add or drop information.
  - Technical terms, proper nouns, abbreviations, and names of theories, methods, laws, products \
and works: keep the original spelling visible. Write the target-language term followed by the \
original term in parentheses, for example "기계 학습(machine learning)". If there is no \
established translation, keep the original term as written. Translate the same term the same way \
every time.
  - Keep numbers, units, symbols, formulas, code and citations as written.
- terms: up to 5 technical terms from the translated text that a learner may not know. For each, \
give the term exactly as written in the original, the target-language term you used, and a short \
explanation. Use an empty list when there are none.

Write the translation, the term translations, and the explanations in the target language given \
in the user message.

{UNTRUSTED_INPUT_RULES}"""

TRANSLATION_PROMPT = PromptSpec(
    kind="translation",
    version="translation-v1",
    system=SYSTEM_PROMPT,
    output_schema=TranslationOutput,
    max_tokens=8192,
    task="Translate the text in <selected_text>, which appears in <sentence>.",
)

PARAGRAPH_TRANSLATION_PROMPT = PromptSpec(
    kind="full_translation",
    version="translation-v1",
    system=SYSTEM_PROMPT,
    output_schema=TranslationOutput,
    max_tokens=8192,
    task=(
        "Translate the whole paragraph in <selected_text>. <previous_sentence> and "
        "<next_sentence> are the sentences just before and after it."
    ),
)


def _tag(name: str, text: str | None) -> str:
    return f"<{name}>{escape(text or '', quote=False)}</{name}>"


def build_translation_request(
    spec: PromptSpec, context: AnalysisContext, text: str, target_language: str
) -> AIRequest:
    """번역 요청. 문단 번역은 문단 전체가 <selected_text>이므로 같은 텍스트를 <sentence>로 두 번
    보내지 않는다."""
    excerpt = [_tag("previous_sentence", context.previous_sentence)]
    if spec.kind != "full_translation":
        excerpt.append(_tag("sentence", context.sentence))
    excerpt.append(_tag("next_sentence", context.next_sentence))
    # target_language는 요청 검증에서 언어 코드 형식만 받으므로 태그 밖에 그대로 둔다.
    user = "\n".join(
        [
            spec.task,
            f"Target language (BCP 47 code): {target_language}",
            "<document_excerpt>",
            *excerpt,
            "</document_excerpt>",
            _tag("selected_text", text),
        ]
    )
    return AIRequest(
        kind=spec.kind,
        system=spec.system,
        user=user,
        output_schema=spec.output_schema,
        max_tokens=spec.max_tokens,
    )
