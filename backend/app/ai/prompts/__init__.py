"""AI 호출 종류별 프롬프트와 출력 스키마. 종류마다 모듈 하나(PromptSpec 하나)를 둔다."""

from app.ai.prompts.common import PromptSpec, build_request
from app.ai.prompts.sentence import SENTENCE_PROMPT, SentenceAnalysis
from app.ai.prompts.word import WORD_PROMPT, WordAnalysis

__all__ = [
    "SENTENCE_PROMPT",
    "WORD_PROMPT",
    "PromptSpec",
    "SentenceAnalysis",
    "WordAnalysis",
    "build_request",
]
