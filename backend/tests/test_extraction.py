"""본문 추출(PDF·HTML)과 세그먼트 분할을 DB 없이 검증한다. PDF는 PyMuPDF로 만든 실제 파일이다."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest

from app.extraction import ExtractionError, Paragraph, normalize_text, pdf, segment_paragraphs
from app.extraction.fetch import FetchedPage
from app.extraction.pdf import extract_pdf
from app.extraction.web import extract_html
from tests import local_site, pdfs

# --- 정규화와 세그먼트 ---


def test_normalize_text_collapses_whitespace_and_removes_control_chars() -> None:
    assert normalize_text("  a\n b\t\tc\x00d  ") == "a b c d"
    # NFD(분해형)로 적은 한글·악센트를 NFC로 합친다.
    assert normalize_text("한 café") == "한 café"
    assert normalize_text("\x00 \n") == ""


def test_segment_offsets_point_into_content() -> None:
    result = segment_paragraphs(
        [
            Paragraph("First  paragraph.\n", page_number=1),
            Paragraph("  \n", page_number=1),  # 빈 문단은 버린다
            Paragraph("Second\nparagraph.", page_number=1),
            Paragraph("Third.", page_number=2),
        ]
    )
    assert result.content == "First paragraph.\n\nSecond paragraph.\n\nThird."
    assert [(s.segment_index, s.page_number) for s in result.segments] == [(0, 1), (1, 1), (2, 2)]
    for segment in result.segments:
        assert result.content[segment.start_offset : segment.end_offset] == segment.original_text
    assert [s.start_offset for s in result.segments] == [0, 18, 37]


# --- PDF ---


def test_extract_pdf_returns_paragraphs_per_page_and_metadata() -> None:
    extracted = extract_pdf(pdfs.text_pdf())
    assert [(p.page_number, normalize_text(p.text)) for p in extracted.paragraphs] == [
        (1, pdfs.SAMPLE_PAGES[0][0]),
        (1, pdfs.SAMPLE_PAGES[0][1]),
        (2, pdfs.SAMPLE_PAGES[1][0]),
    ]
    assert extracted.title == pdfs.SAMPLE_TITLE
    assert extracted.author == pdfs.SAMPLE_AUTHOR


def test_extract_pdf_without_metadata() -> None:
    extracted = extract_pdf(pdfs.text_pdf(title="", author=""))
    assert (extracted.title, extracted.author) == (None, None)


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (pdfs.encrypted_pdf(), "PDF_ENCRYPTED"),
        (pdfs.image_only_pdf(), "PDF_NO_TEXT"),
        (pdfs.corrupted_pdf(), "PDF_INVALID"),
        (pdfs.empty_page_tree_pdf(), "PDF_INVALID"),
    ],
    ids=["encrypted", "image-only", "corrupted", "no-pages"],
)
def test_extract_pdf_failures_have_reason(data: bytes, code: str) -> None:
    with pytest.raises(ExtractionError) as info:
        extract_pdf(data)
    assert info.value.code == code
    assert info.value.message


def test_pdf_extraction_runs_one_at_a_time(monkeypatch: pytest.MonkeyPatch) -> None:
    # PyMuPDF는 스레드 안전하지 않다. 백그라운드 처리 스레드 여러 개가 동시에 들어오지 않아야 한다.
    active = 0
    peak = 0
    counter = threading.Lock()
    real = pdf._extract_pdf

    def tracked(data: bytes):  # type: ignore[no-untyped-def]
        nonlocal active, peak
        with counter:
            active += 1
            peak = max(peak, active)
        time.sleep(0.02)
        try:
            return real(data)
        finally:
            with counter:
                active -= 1

    monkeypatch.setattr(pdf, "_extract_pdf", tracked)
    data = pdfs.text_pdf()
    with ThreadPoolExecutor(max_workers=6) as executor:
        results = list(executor.map(extract_pdf, [data] * 6))
    assert peak == 1
    assert all(len(r.paragraphs) == 3 for r in results)


# --- HTML(Trafilatura) ---


def page(body: str | bytes, charset: str | None = "utf-8") -> FetchedPage:
    data = body.encode() if isinstance(body, str) else body
    return FetchedPage(url="http://news.example/article", body=data, charset=charset)


def test_extract_html_returns_metadata_and_paragraphs() -> None:
    extracted = extract_html(page(local_site.ARTICLE_HTML))
    assert extracted.title == local_site.ARTICLE_TITLE
    assert extracted.author == local_site.ARTICLE_AUTHOR
    assert extracted.published_date == date.fromisoformat(local_site.ARTICLE_DATE)
    texts = [normalize_text(p.text) for p in extracted.paragraphs]
    # 내비게이션·푸터는 빠지고 본문 문단만 남는다.
    assert texts[-3:] == local_site.ARTICLE_PARAGRAPHS
    assert all("Copyright" not in t and "About" not in t for t in texts)
    assert all(p.page_number is None for p in extracted.paragraphs)


def test_extract_html_uses_header_charset() -> None:
    html = local_site.ARTICLE_HTML.replace('<meta charset="utf-8">', "").replace(
        local_site.ARTICLE_PARAGRAPHS[0], "Le café coûte trois euros. " * 6
    )
    extracted = extract_html(page(html.encode("iso-8859-1"), charset="iso-8859-1"))
    assert any("Le café coûte trois euros." in p.text for p in extracted.paragraphs)


def test_extract_html_without_article_is_web_no_content() -> None:
    with pytest.raises(ExtractionError) as info:
        extract_html(page("<html><head><title>x</title></head><body></body></html>"))
    assert info.value.code == "WEB_NO_CONTENT"
