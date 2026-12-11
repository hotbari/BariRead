"""선택 위치에서 분석 문맥(선택 문장과 앞뒤 문장)을 만든다.

문맥은 서버에 저장된 본인 문서의 세그먼트(문단)로만 만든다(클라이언트가 보낸 문맥을 믿지 않는다).
선택이 문단의 첫 문장이면 앞 문장은 이전 세그먼트의 마지막 문장, 마지막 문장이면 뒤 문장은 다음
세그먼트의 첫 문장이다. 문서 전체를 보내지 않도록 각 부분의 길이를 CONTEXT_CHARS로 자른다.

문장은 마침표·물음표·느낌표(와 뒤따르는 닫는 따옴표·괄호) 다음의 공백에서 나눈다. "Dr." 같은
약어에서도 나뉘는 단순한 규칙이며, 그 경우 문맥이 조금 짧아질 뿐 분석은 그대로 된다.
"""

import re

from pydantic import BaseModel, Field

# 선택 문장의 선택 앞뒤, 앞 문장, 뒤 문장 각각에 넣는 최대 글자 수
CONTEXT_CHARS = 300
ELLIPSIS = "…"

SENTENCE_BREAK = re.compile(r"[.!?…]+[\"'”’)\]]*\s+")


class AnalysisContext(BaseModel):
    """분석에 쓴 문맥(PRD 9.3 "분석에 사용한 문맥을 기록한다")."""

    previous_sentence: str | None = Field(description="앞 문장. 문서의 처음이면 null")
    sentence: str = Field(description="선택 텍스트가 든 문장(길면 선택 주변만)")
    next_sentence: str | None = Field(description="뒤 문장. 문서의 끝이면 null")


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """문장마다 (시작, 끝) 위치. 끝은 포함하지 않으며 뒤따르는 공백을 포함한다."""
    spans: list[tuple[int, int]] = []
    start = 0
    for match in SENTENCE_BREAK.finditer(text):
        spans.append((start, match.end()))
        start = match.end()
    if start < len(text):
        spans.append((start, len(text)))
    return spans


def _span_at(spans: list[tuple[int, int]], offset: int) -> int:
    return next(i for i, (start, end) in enumerate(spans) if start <= offset < end)


def _text(text: str, span: tuple[int, int]) -> str:
    return text[span[0] : span[1]].strip()


def _head(text: str | None) -> str | None:
    if not text:
        return None
    return text if len(text) <= CONTEXT_CHARS else text[:CONTEXT_CHARS].rstrip() + ELLIPSIS


def _tail(text: str | None) -> str | None:
    if not text:
        return None
    return text if len(text) <= CONTEXT_CHARS else ELLIPSIS + text[-CONTEXT_CHARS:].lstrip()


def _first_sentence(text: str | None) -> str | None:
    spans = sentence_spans(text or "")
    return _text(text, spans[0]) if spans else None


def _last_sentence(text: str | None) -> str | None:
    spans = sentence_spans(text or "")
    return _text(text, spans[-1]) if spans else None


def build_context(
    text: str, start: int, end: int, previous_text: str | None, next_text: str | None
) -> AnalysisContext:
    """text[start:end]를 선택했을 때의 문맥. previous_text·next_text는 앞뒤 세그먼트 원문."""
    spans = sentence_spans(text)
    first, last = _span_at(spans, start), _span_at(spans, end - 1)
    # 선택이 여러 문장에 걸치면 그 문장들을 모두 선택 문장으로 둔다. 너무 길면 선택 주변만 남긴다.
    low = max(spans[first][0], start - CONTEXT_CHARS)
    high = min(spans[last][1], end + CONTEXT_CHARS)
    sentence = text[low:high].strip()
    if low > spans[first][0]:
        sentence = ELLIPSIS + sentence
    if high < spans[last][1]:
        sentence += ELLIPSIS

    previous = _text(text, spans[first - 1]) if first > 0 else _last_sentence(previous_text)
    following = _text(text, spans[last + 1]) if last + 1 < len(spans) else None
    if following is None:
        following = _first_sentence(next_text)
    return AnalysisContext(
        previous_sentence=_tail(previous), sentence=sentence, next_sentence=_head(following)
    )
