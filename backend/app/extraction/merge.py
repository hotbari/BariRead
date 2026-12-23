"""PDF 텍스트 블록을 문장이 끊기지 않는 문단으로 잇는다.

PyMuPDF의 블록은 레이아웃(줄 간격·위치)으로 나뉘어, 2단 편집에서는 한 문단이 단 경계에서
둘로 쪼개지고 줄 끝 하이픈(`retriev-\\ning`)이 남는다. 문단 사이에는 각주와 여백 스탬프도
끼어든다. 이 모듈은 한 페이지의 블록 텍스트 목록을 받아 다음 규칙으로 잇는다. LLM은 쓰지 않아
결과가 결정적이고 비용이 없다.

- 줄 끝 하이픈은 다음 글자가 소문자일 때만 지우고 단어를 잇는다.
- 문장 부호로 끝나지 않은 블록 뒤에 소문자로 시작하는 블록이 오면 한 문단으로 잇는다.
- 사이에 낀 각주·스탬프·쪽 번호는 잇는 대상에서 빼고, 문단이 끝난 뒤에 따로 둔다.
- 제목처럼 짧은 블록은 뒤 블록이 문장을 끝낼 때만 잇는다(프롬프트 예시처럼 짧은 줄로 나뉜 문장은
  잇고, 제목 뒤 작성자 이름처럼 끝나지 않는 블록은 잇지 않는다).
- 합친 길이는 MAX_MERGED_CHARS를 넘기지 않는다.

쪽 경계는 잇지 않는다. 화면이 현재 쪽의 세그먼트에서 선택한 글을 찾으므로, 쪽에 걸친
세그먼트는 선택과 하이라이트를 어긋나게 한다. 영어처럼 소문자가 있는 문자를 쓰는 문서를 기준으로
한 규칙이다. 대소문자가 없는 문자는 잇지 않고 그대로 둔다.
"""

import re

MAX_MERGED_CHARS = 1500
# 이 길이 이하이고 문장 부호로 끝나지 않으면 제목일 수 있다(뒤 블록이 문장을 끝낼 때만 잇는다).
HEADING_MAX_CHARS = 50

_SENTENCE_END = (".", "?", "!", ":", ";", ")", "]", "}", '"', "'", "”", "’", "»", "…")
# 줄 끝 하이픈 뒤 소문자가 이어지면 한 단어가 줄바꿈으로 쪼개진 것이다.
_LINE_END_HYPHEN = re.compile(r"(?<=[^\W\d_])-[ \t]*\n[ \t]*(?=[a-z])")
# 각주 표시, arXiv 여백 스탬프, 쪽 번호만 있는 블록
_NOISE = re.compile(r"^\s*(?:[*†‡]|arXiv:|\d{1,4}\s*$)")


def _dehyphenate(text: str) -> str:
    return _LINE_END_HYPHEN.sub("", text)


def _starts_lowercase(text: str) -> bool:
    stripped = text.lstrip()
    return bool(stripped) and stripped[0].islower()


def _is_closed(text: str) -> bool:
    return " ".join(text.split()).endswith(_SENTENCE_END)


def _is_short(text: str) -> bool:
    return len(" ".join(text.split())) <= HEADING_MAX_CHARS


def looks_like_heading(text: str) -> bool:
    """짧고 문장 부호로 끝나지 않는 블록(제목·소제목일 수 있다)."""
    return bool(text.strip()) and _is_short(text) and not _is_closed(text)


def _join(head: str, tail: str) -> str:
    head = head.rstrip()
    # 블록 끝에서 하이픈으로 끊긴 단어는 하이픈을 지우고 잇는다.
    if head.endswith("-") and len(head) > 1 and head[-2].isalpha() and _starts_lowercase(tail):
        return head[:-1] + tail.lstrip()
    return f"{head} {tail.lstrip()}"


def merge_blocks(blocks: list[str]) -> list[str]:
    """한 페이지의 블록 텍스트 목록을 이어 붙인 문단 목록으로 바꾼다."""
    return [text for text, _ in merge_block_groups(blocks)]


def merge_block_groups(blocks: list[str]) -> list[tuple[str, list[int]]]:
    """merge_blocks와 같되, 문단마다 이어 붙인 원래 블록의 번호(blocks의 위치)도 함께 돌려준다."""
    merged: list[tuple[str, list[int]]] = []
    deferred: list[tuple[str, list[int]]] = []
    pending: int | None = None
    for number, raw in enumerate(blocks):
        block = _dehyphenate(raw)
        if _NOISE.match(block):
            deferred.append((block, [number]))
            continue
        if (
            pending is not None
            and _starts_lowercase(block)
            and len(merged[pending][0]) + len(block) + 1 <= MAX_MERGED_CHARS
            and (not _is_short(merged[pending][0]) or _is_closed(block))
        ):
            text, numbers = merged[pending]
            merged[pending] = (_join(text, block), [*numbers, number])
        else:
            merged.extend(deferred)
            deferred = []
            merged.append((block, [number]))
            pending = len(merged) - 1
        # 문장 부호로 끝나지 않았으면 뒤 블록이 이어질 수 있다.
        text = merged[pending][0]
        if not text.strip() or _is_closed(text):
            merged.extend(deferred)
            deferred = []
            pending = None
    merged.extend(deferred)
    return merged
