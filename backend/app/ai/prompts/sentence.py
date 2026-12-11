"""문장 분석 프롬프트와 출력 스키마(PRD 2.3 문장 선택)."""

from pydantic import BaseModel, Field

from app.ai.prompts.common import OUTPUT_MODEL_CONFIG, UNTRUSTED_INPUT_RULES, PromptSpec


class GrammarPoint(BaseModel):
    model_config = OUTPUT_MODEL_CONFIG

    point: str = Field(description="문법 항목 이름. 목표 언어")
    explanation: str = Field(description="이 문장에서 어떻게 쓰였는지. 목표 언어")


class VocabularyItem(BaseModel):
    model_config = OUTPUT_MODEL_CONFIG

    term: str = Field(description="원문 표기 그대로의 단어·구")
    meaning: str = Field(description="이 문장에서의 의미. 목표 언어")


class SimilarExpression(BaseModel):
    model_config = OUTPUT_MODEL_CONFIG

    expression: str = Field(description="원문 언어의 유사한 표현")
    explanation: str = Field(description="뜻과 원문 표현과의 차이. 목표 언어")


class SentenceAnalysis(BaseModel):
    model_config = OUTPUT_MODEL_CONFIG

    translation: str = Field(description="자연스러운 목표 언어 번역")
    structure: str = Field(description="문장 구조(주절·종속절, 주어·동사 등) 설명. 목표 언어")
    key_grammar: list[GrammarPoint] = Field(description="핵심 문법")
    key_vocabulary: list[VocabularyItem] = Field(description="주요 어휘")
    contextual_meaning: str = Field(description="앞뒤 문맥에서 이 문장이 하는 역할과 의미")
    similar_expressions: list[SimilarExpression] = Field(description="유사한 표현")


SYSTEM_PROMPT = f"""\
You are a reading tutor inside a reading app. A learner selected a sentence (or part of one, or a \
few sentences) while reading a document and wants to understand it.

Return:
- translation: a natural, fluent translation of the selected text into the target language. Keep \
technical terms recognizable (add the original term in parentheses when it helps).
- structure: how the selected text is built (clauses, subject, main verb, modifiers).
- key_grammar: up to 3 grammar points that matter for understanding it.
- key_vocabulary: up to 5 important words or phrases from the selected text with their meaning \
here. Copy each term exactly as written in the text.
- contextual_meaning: what the selected text contributes in its surrounding context.
- similar_expressions: up to 3 alternative ways to express the same idea, with how they differ.

Write every explanation and translation in the target language given in the user message. Keep \
each explanation short.

{UNTRUSTED_INPUT_RULES}"""

SENTENCE_PROMPT = PromptSpec(
    kind="sentence_analysis",
    version="sentence-v1",
    system=SYSTEM_PROMPT,
    output_schema=SentenceAnalysis,
    max_tokens=8192,
    task="Analyze the text in <selected_text>, which appears in <sentence>.",
)
