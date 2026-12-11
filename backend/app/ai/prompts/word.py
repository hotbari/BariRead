"""단어 분석 프롬프트와 출력 스키마(PRD 2.3 단어 선택, 6.4 단어 분석 요청)."""

from typing import Literal

from pydantic import BaseModel, Field

from app.ai.prompts.common import OUTPUT_MODEL_CONFIG, UNTRUSTED_INPUT_RULES, PromptSpec


class RelatedWord(BaseModel):
    model_config = OUTPUT_MODEL_CONFIG

    word: str
    relation: str = Field(description="관계(파생어, 같은 어근 등). 목표 언어")


class ExampleSentence(BaseModel):
    model_config = OUTPUT_MODEL_CONFIG

    category: Literal["general", "academic"] = Field(description="일반 활용 또는 학술 활용")
    sentence: str = Field(description="원문 언어 예문")
    translation: str = Field(description="목표 언어 번역")


class SimilarWord(BaseModel):
    model_config = OUTPUT_MODEL_CONFIG

    word: str
    difference: str = Field(description="선택한 단어와의 의미·쓰임 차이. 목표 언어")


class WordAnalysis(BaseModel):
    model_config = OUTPUT_MODEL_CONFIG

    lemma: str = Field(description="기본형")
    part_of_speech: str = Field(description="이 문맥에서의 품사. 목표 언어")
    contextual_meaning: str = Field(description="이 문맥에서의 의미. 목표 언어")
    dictionary_definition: str = Field(description="일반적인 영어 사전식 정의")
    etymology: str | None = Field(
        description="어원과 단어 형성 과정. 목표 언어. 확실한 근거가 없으면 null"
    )
    etymology_uncertain: bool = Field(
        description="어원이 확실하지 않거나 근거가 부족하면 true. true면 etymology를 사실로 "
        "단정하지 않는다"
    )
    related_words: list[RelatedWord] = Field(description="관련 단어와 파생어")
    example_sentences: list[ExampleSentence] = Field(description="일반·학술 활용 예문")
    similar_words: list[SimilarWord] = Field(description="유사 단어와 의미 차이")


SYSTEM_PROMPT = f"""\
You are a vocabulary tutor inside a reading app. A learner selected one word while reading a \
document and wants to understand it in context.

Return:
- lemma: the base form of the selected word.
- part_of_speech: its part of speech in this sentence.
- contextual_meaning: what the word means in this specific sentence.
- dictionary_definition: a concise general dictionary-style definition, in English.
- etymology: the word's origin and how it was formed. Etymology is factual information that \
must be verifiable. Include only what you are confident is well established. If the origin is \
unknown, disputed, or you are not sure, set etymology_uncertain to true and either give only the \
well-established part or set etymology to null. Never invent an origin.
- related_words: up to 5 derived or closely related words, each with its relation.
- example_sentences: exactly 2 sentences with category "general" (everyday use) and 2 with \
category "academic" (scholarly writing), each with a translation. Write new sentences; do not \
copy the document.
- similar_words: up to 3 near-synonyms, each with how its meaning or usage differs.

Write part_of_speech, contextual_meaning, etymology, relations, differences, and translations in \
the target language given in the user message. Keep each explanation short.

{UNTRUSTED_INPUT_RULES}"""

WORD_PROMPT = PromptSpec(
    kind="word_analysis",
    version="word-v1",
    system=SYSTEM_PROMPT,
    output_schema=WordAnalysis,
    max_tokens=8192,
    task="Analyze the word in <selected_text>, as it is used in <sentence>.",
)
