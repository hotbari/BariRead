"""AI 호출 종류별 프롬프트와 출력 스키마. 종류마다 모듈 하나(PromptSpec 하나)를 둔다."""

from app.ai.prompts.common import PromptSpec, build_request
from app.ai.prompts.personalized import (
    PERSONALIZED_EXAMPLES_PROMPT,
    PersonalizedExamples,
    SavedContext,
    SavedWord,
    build_personalized_request,
)
from app.ai.prompts.sentence import SENTENCE_PROMPT, SentenceAnalysis
from app.ai.prompts.translation import (
    PARAGRAPH_TRANSLATION_PROMPT,
    TRANSLATION_PROMPT,
    TermNote,
    TranslationOutput,
    build_translation_request,
)
from app.ai.prompts.word import WORD_PROMPT, WordAnalysis

__all__ = [
    "PARAGRAPH_TRANSLATION_PROMPT",
    "PERSONALIZED_EXAMPLES_PROMPT",
    "SENTENCE_PROMPT",
    "TRANSLATION_PROMPT",
    "WORD_PROMPT",
    "PersonalizedExamples",
    "PromptSpec",
    "SavedContext",
    "SavedWord",
    "SentenceAnalysis",
    "TermNote",
    "TranslationOutput",
    "WordAnalysis",
    "build_personalized_request",
    "build_request",
    "build_translation_request",
]
