"""문서 본문 추출(PDF·웹 아티클)의 공통 결과 형식과 실패 사유.

추출 함수는 DB를 모른다. 문단 목록과 메타데이터(ExtractedDocument)를 돌려주거나, 사용자에게 보여 줄
실패 사유를 담은 ExtractionError를 던진다. 저장과 상태 전이는 app/services/processing.py가 맡는다.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

# documents.failure_code 값. 사용자에게 보여 줄 문장은 failure_message에 따로 둔다.
FailureCode = Literal[
    "PDF_ENCRYPTED",  # 암호가 걸린 PDF
    "PDF_INVALID",  # 열 수 없거나 페이지가 없는(손상된) PDF
    "PDF_NO_TEXT",  # 텍스트 층이 없는 PDF(스캔본 등. OCR은 하지 않는다)
    "PDF_TOO_LARGE",  # 추출 한도(시간·메모리·페이지 콘텐츠 크기·글자 수)를 넘는 PDF
    "FILE_MISSING",  # 저장소에 원본 파일이 없다
    "URL_BLOCKED",  # 사설·루프백·링크로컬 등 내부 주소(리다이렉트 포함)
    "ROBOTS_DISALLOWED",  # robots.txt가 허용하지 않거나 확인할 수 없다
    "FETCH_TIMEOUT",  # 연결·응답 시간 초과
    "FETCH_HTTP_ERROR",  # 200이 아닌 응답(401·403·404·5xx 등)
    "FETCH_FAILED",  # DNS 실패, 연결 거부 등
    "TOO_MANY_REDIRECTS",
    "RESPONSE_TOO_LARGE",
    "UNSUPPORTED_CONTENT_TYPE",  # HTML이 아니거나 압축된 응답
    "WEB_NO_CONTENT",  # 페이지에서 본문을 찾지 못했다
    "INTERNAL_ERROR",  # 예상하지 못한 서버 오류
]

# 메타데이터에서 가져온 제목·작성자의 최대 길이. API의 Title·Author 제한과 같다.
MAX_METADATA_LENGTH = 500
PARAGRAPH_SEPARATOR = "\n\n"

_WHITESPACE = re.compile(r"\s+")


class ExtractionError(Exception):
    """추출 실패. code는 documents.failure_code, message는 사용자에게 보여 줄 문장이다."""

    def __init__(self, code: FailureCode, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code: FailureCode = code
        self.message = message


@dataclass
class Paragraph:
    text: str
    page_number: int | None = None
    # 문단 글자 대부분이 굵게·기울임인가(PDF만 채운다). 번역문을 같은 서식으로 보여 줄 때 쓴다.
    bold: bool = False
    italic: bool = False


@dataclass
class ExtractedDocument:
    paragraphs: list[Paragraph]
    title: str | None = None
    author: str | None = None
    published_date: date | None = None


@dataclass
class SegmentDraft:
    segment_index: int
    page_number: int | None
    original_text: str
    start_offset: int
    end_offset: int
    bold: bool = False
    italic: bool = False


@dataclass
class SegmentedText:
    content: str
    segments: list[SegmentDraft] = field(default_factory=list)


def normalize_text(raw: str) -> str:
    """문단 하나의 텍스트를 정규화한다.

    NFC로 맞추고, 제어 문자(NUL 포함. Postgres text에 넣을 수 없다)를 공백으로 바꾼 뒤
    연속 공백·줄바꿈을 공백 하나로 줄이고 앞뒤 공백을 뗀다.
    """
    text = unicodedata.normalize("NFC", raw)
    text = "".join(" " if unicodedata.category(ch) == "Cc" else ch for ch in text)
    return _WHITESPACE.sub(" ", text).strip()


def normalize_metadata(raw: str | None) -> str | None:
    """PDF·HTML 메타데이터의 제목·작성자. 비었으면 None, 길면 MAX_METADATA_LENGTH자로 자른다."""
    if raw is None:
        return None
    return normalize_text(raw)[:MAX_METADATA_LENGTH].strip() or None


def segment_paragraphs(paragraphs: list[Paragraph]) -> SegmentedText:
    """문단 목록을 document_contents 전체 텍스트와 세그먼트로 만든다.

    전체 텍스트는 정규화한 문단을 빈 줄(PARAGRAPH_SEPARATOR)로 이은 것이고, 세그먼트의 start_offset·
    end_offset은 그 텍스트 안의 문자(유니코드 코드 포인트) 위치다(end는 포함하지 않는다). 정규화 후
    빈 문단은 버린다.
    """
    content_parts: list[str] = []
    segments: list[SegmentDraft] = []
    offset = 0
    for paragraph in paragraphs:
        text = normalize_text(paragraph.text)
        if not text:
            continue
        if segments:
            offset += len(PARAGRAPH_SEPARATOR)
        segments.append(
            SegmentDraft(
                segment_index=len(segments),
                page_number=paragraph.page_number,
                original_text=text,
                start_offset=offset,
                end_offset=offset + len(text),
                bold=paragraph.bold,
                italic=paragraph.italic,
            )
        )
        content_parts.append(text)
        offset += len(text)
    return SegmentedText(content=PARAGRAPH_SEPARATOR.join(content_parts), segments=segments)
