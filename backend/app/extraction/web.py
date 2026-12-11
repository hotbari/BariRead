"""Trafilatura로 웹 아티클의 본문과 메타데이터를 추출한다.

가져오기는 app/extraction/fetch.py(SafeFetcher)가 맡고, Trafilatura는 받은 HTML만 다룬다
(Trafilatura의 다운로드 기능은 쓰지 않는다). 세그먼트는 Trafilatura가 나눈 문단(본문 텍스트의 줄)
단위다.
"""

from datetime import date

import trafilatura

from app.extraction import ExtractedDocument, ExtractionError, Paragraph, normalize_metadata
from app.extraction.fetch import FetchedPage, SafeFetcher


def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _decode(page: FetchedPage) -> bytes | str:
    # 응답 헤더의 charset을 먼저 따른다. 없거나 모르는 이름이면 Trafilatura가 문서에서 추정한다.
    if page.charset:
        try:
            return page.body.decode(page.charset, errors="replace")
        except LookupError:
            pass
    return page.body


def extract_html(page: FetchedPage) -> ExtractedDocument:
    """가져온 HTML에서 제목·작성자·발행일·본문 문단을 뽑는다. 본문이 없으면 WEB_NO_CONTENT."""
    result = trafilatura.bare_extraction(
        _decode(page), url=page.url, with_metadata=True, include_comments=False
    )
    text = getattr(result, "text", None) or ""
    paragraphs = [Paragraph(text=line) for line in text.splitlines() if line.strip()]
    if not paragraphs:
        raise ExtractionError("WEB_NO_CONTENT", "웹 페이지에서 본문을 찾지 못했다")
    return ExtractedDocument(
        paragraphs=paragraphs,
        title=normalize_metadata(result.title),
        author=normalize_metadata(result.author),
        published_date=_parse_date(result.date),
    )


def extract_web(url: str, fetcher: SafeFetcher) -> ExtractedDocument:
    """URL을 가져와(robots.txt·주소 검사 포함) 본문을 추출한다. 실패하면 ExtractionError."""
    return extract_html(fetcher.fetch_html(url))
