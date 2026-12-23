"""본문 추출(PDF·HTML)과 세그먼트 분할을 DB 없이 검증한다. PDF는 PyMuPDF로 만든 실제 파일이다."""

import sys
import time
from datetime import date

import pymupdf
import pytest

from app.extraction import ExtractionError, Paragraph, normalize_text, segment_paragraphs
from app.extraction.fetch import FetchedPage
from app.extraction.merge import merge_block_groups, merge_blocks
from app.extraction.pdf import PdfLimits, _extract_pdf, extract_pdf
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


def test_extract_pdf_marks_bold_and_italic_paragraphs() -> None:
    extracted = extract_pdf(pdfs.styled_pdf())
    assert [(p.bold, p.italic) for p in extracted.paragraphs] == [
        (True, False),
        (False, True),
        (False, False),
    ]
    segments = segment_paragraphs(extracted.paragraphs).segments
    assert [(s.bold, s.italic) for s in segments] == [(True, False), (False, True), (False, False)]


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


@pytest.mark.parametrize(
    "data",
    [
        pdfs.flate_bomb_pdf(),
        pdfs.xobject_bomb_pdf(),
        # 측정을 피하려는 변형: 이름 이스케이프(`#30`은 `0`), 이름과 Do 사이 주석, 줄바꿈,
        # 토크나이저를 문자열 안으로 착각시키려는 인라인 이미지 데이터의 `(`
        pdfs.xobject_bomb_pdf(invoke=b" q /fzFrm#30 Do Q "),
        pdfs.xobject_bomb_pdf(invoke=b" q /fzFrm0 %c\nDo Q "),
        pdfs.xobject_bomb_pdf(invoke=b"\n/fzFrm0\nDo\n"),
        pdfs.xobject_bomb_pdf(prefix=b"BI /W 1 /H 1 /CS /G /BPC 8 ID (( EI "),
    ],
    ids=["flate", "xobject", "name-escape", "comment", "newlines", "inline-image"],
)
def test_pdf_bombs_are_rejected_before_text_extraction(data: bytes) -> None:
    assert len(data) < 64 * 1024
    started = time.monotonic()
    with pytest.raises(ExtractionError) as info:
        extract_pdf(data)
    assert info.value.code == "PDF_TOO_LARGE"
    # 텍스트를 뽑기 전에 콘텐츠 크기로 거르므로 금방 끝난다. 거르지 않고 뽑으면 압축 폭탄은
    # 2백만 자에 7초·1.5GB(macOS 실측), XObject 폭탄은 7초·1GB가 든다.
    assert time.monotonic() - started < 3


def test_small_repeated_xobject_is_allowed() -> None:
    # 같은 Form XObject를 몇 번 그리는 정상 PDF는 통과한다.
    extracted = extract_pdf(pdfs.xobject_bomb_pdf(repeat=3))
    assert len(extracted.paragraphs) >= 3


def test_pdf_text_char_limit() -> None:
    with pytest.raises(ExtractionError) as info:
        extract_pdf(pdfs.text_pdf(), PdfLimits(max_text_chars=50))
    assert info.value.code == "PDF_TOO_LARGE"


def test_pdf_extraction_time_limit_kills_child() -> None:
    # 자식 프로세스가 시한 안에 답하지 않으면 죽이고 PDF_TOO_LARGE로 남긴다.
    with pytest.raises(ExtractionError) as info:
        extract_pdf(
            pdfs.flate_bomb_pdf(4_000_000),
            PdfLimits(timeout_seconds=0.5, page_content_bytes=10**9),
        )
    assert info.value.code == "PDF_TOO_LARGE"


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="RLIMIT_AS는 Linux에서만 적용된다")
def test_pdf_extraction_memory_limit() -> None:
    # 콘텐츠 측정을 끄고(예산을 크게) 메모리 한도만으로 폭탄을 막는다.
    limits = PdfLimits(memory_bytes=768 * 1024 * 1024, page_content_bytes=10**9, timeout_seconds=60)
    with pytest.raises(ExtractionError) as info:
        extract_pdf(pdfs.flate_bomb_pdf(), limits)
    assert info.value.code == "PDF_TOO_LARGE"


@pytest.mark.parametrize(
    ("message", "code"),
    [
        # Linux CI에서 RLIMIT_AS를 넘겼을 때 get_text가 실제로 낸 메시지(FZ_ERROR_SYSTEM = 2)
        ("code=2: calloc (4104 x 1 bytes) failed", "PDF_TOO_LARGE"),
        ("code=2: realloc (357618240 bytes) failed", "PDF_TOO_LARGE"),
        ("code=2: malloc (1048576 bytes) failed", "PDF_TOO_LARGE"),
        # 크기 계산이 넘친 것은 메모리 한도가 아니라 파일에 적힌 크기가 잘못된 것이다.
        ("code=2: calloc (4294967296 x 4294967296 bytes) failed (overflow)", "PDF_INVALID"),
        ("code=7: syntax error in content stream", "PDF_INVALID"),
    ],
    ids=["calloc", "realloc", "malloc", "overflow", "format"],
)
def test_mupdf_errors_during_text_extraction_are_classified(
    monkeypatch: pytest.MonkeyPatch, message: str, code: str
) -> None:
    # 자식 프로세스 없이 _extract_pdf를 직접 불러 MuPDF 예외의 분류만 본다(모든 OS에서 돈다).
    def fail(*args: object, **kwargs: object) -> None:
        raise RuntimeError(message)

    monkeypatch.setattr(pymupdf.Page, "get_text", fail)
    with pytest.raises(ExtractionError) as info:
        _extract_pdf(pdfs.text_pdf(), PdfLimits())
    assert info.value.code == code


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


def test_merge_blocks_joins_split_paragraph_and_removes_line_end_hyphen() -> None:
    blocks = [
        "turn can now handle contexts (Chen et al.,\n2023), though they suffer from a\n",
        "problem. Therefore, retriev-\ning precise information is important and so on and so on.",
    ]
    assert merge_blocks(blocks) == [
        "turn can now handle contexts (Chen et al.,\n2023), though they suffer from a problem. "
        "Therefore, retrieving precise information is important and so on and so on."
    ]


def test_merge_blocks_joins_word_hyphenated_at_block_end() -> None:
    blocks = [
        "Further sub-sections discuss the organization of each topic and a line is sub-\n",
        "sections.",
    ]
    assert merge_blocks(blocks) == [
        "Further sub-sections discuss the organization of each topic and a line is subsections."
    ]


def test_merge_blocks_keeps_hyphen_before_uppercase() -> None:
    assert merge_blocks(["We fine-tune a pre-\nBERT model."]) == [
        "We fine-tune a pre-\nBERT model."
    ]


def test_merge_blocks_defers_footnote_and_stamp_until_paragraph_ends() -> None:
    blocks = [
        "The burgeoning interest in retrieval augmented generation has led to studies where models",
        "*Work done while at IBM.",
        "arXiv:2609.03874v2 [cs.AI] 13 Oct 2026",
        "can now handle large contexts and long inputs without any trouble at all.",
        "In this work, we address the limitation.",
    ]
    assert merge_blocks(blocks) == [
        "The burgeoning interest in retrieval augmented generation has led to studies where models "
        "can now handle large contexts and long inputs without any trouble at all.",
        "*Work done while at IBM.",
        "arXiv:2609.03874v2 [cs.AI] 13 Oct 2026",
        "In this work, we address the limitation.",
    ]


def test_merge_blocks_does_not_join_headings_or_capitalized_blocks() -> None:
    blocks = [
        "1 Introduction",
        "the next block starts in lowercase but follows a heading",
        "Abstract",
        "Retrieval is key.",
    ]
    assert merge_blocks(blocks) == blocks


def test_merge_blocks_joins_short_lines_only_when_next_block_ends_sentence() -> None:
    # 짧은 줄로 나뉜 문장은 잇고, 제목 뒤 작성자 이름처럼 끝나지 않는 블록은 잇지 않는다.
    blocks = [
        "How people will make money with AI in 2027",
        "draven",
        "where I've worked, which businesses I know",
        "from the inside, and what I do well.",
    ]
    assert merge_blocks(blocks) == [
        "How people will make money with AI in 2027",
        "draven",
        "where I've worked, which businesses I know from the inside, and what I do well.",
    ]


def test_merge_blocks_does_not_join_after_sentence_end_or_before_capital() -> None:
    blocks = [
        "This paragraph is complete and long enough to be a real paragraph here.",
        "and this starts lowercase",
        "Next Para opens long enough without a period but starts with a capital letter",
    ]
    assert merge_blocks(blocks) == blocks


def test_merge_block_groups_returns_source_block_numbers() -> None:
    blocks = [
        "The method was evaluated on three benchmarks and compared with",
        "*Footnote.",
        "two strong baselines.",
        "Next paragraph.",
    ]
    assert merge_block_groups(blocks) == [
        (
            "The method was evaluated on three benchmarks and compared with two strong baselines.",
            [0, 2],
        ),
        ("*Footnote.", [1]),
        ("Next paragraph.", [3]),
    ]


def test_merge_blocks_respects_length_limit() -> None:
    first = "a " * 700 + "open end of the paragraph"
    second = "continues here " * 10
    assert merge_blocks([first, second]) == [first, second]
