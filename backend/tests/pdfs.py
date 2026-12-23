"""테스트용 실제 PDF를 PyMuPDF로 만든다(바이너리 파일을 커밋하지 않는다)."""

import pymupdf

# 페이지마다 문단 목록. 각 문단은 별도 텍스트 상자에 넣어 PDF에서 블록 하나가 된다.
SAMPLE_PAGES = [
    [
        "Reading a book in its original language is one of the most rewarding ways to "
        "learn a language.",
        "You meet the author's own words, rhythms, and idioms instead of a translator's choices.",
    ],
    ["Over time the habit builds the vocabulary that textbooks alone rarely provide."],
]
SAMPLE_TITLE = "Reading in the Original"
SAMPLE_AUTHOR = "Ada Lovelace"


def text_pdf(
    pages: list[list[str]] = SAMPLE_PAGES,
    *,
    title: str = SAMPLE_TITLE,
    author: str = SAMPLE_AUTHOR,
) -> bytes:
    document = pymupdf.open()
    for paragraphs in pages:
        page = document.new_page()
        top = 72
        for text in paragraphs:
            page.insert_textbox(pymupdf.Rect(72, top, 540, top + 100), text, fontsize=11)
            top += 120
    document.set_metadata({"title": title, "author": author})
    return document.tobytes(garbage=4, deflate=True)


def styled_pdf() -> bytes:
    """굵은 제목, 기울인 문단, 보통 문단이 한 페이지에 있는 PDF(Base 14 글꼴)."""
    document = pymupdf.open()
    page = document.new_page()
    for top, text, font in [
        (72, "A Bold Heading", "hebo"),
        (192, "An italic paragraph that quotes someone at length.", "heit"),
        (312, "A regular paragraph with plain text.", "helv"),
    ]:
        page.insert_textbox(pymupdf.Rect(72, top, 540, top + 100), text, fontsize=11, fontname=font)
    return document.tobytes(garbage=4, deflate=True)


def encrypted_pdf() -> bytes:
    """사용자 암호가 걸린 PDF(AES-256)."""
    document = pymupdf.open(stream=text_pdf(), filetype="pdf")
    return document.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="user-secret", owner_pw="owner-secret"
    )


def image_only_pdf() -> bytes:
    """텍스트 층 없이 이미지만 있는 PDF(스캔본과 같은 모양)."""
    document = pymupdf.open()
    page = document.new_page()
    pixmap = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 40, 40), False)
    pixmap.clear_with(128)
    page.insert_image(pymupdf.Rect(72, 72, 272, 272), pixmap=pixmap)
    return document.tobytes(garbage=4, deflate=True)


def flate_bomb_pdf(chars: int = 16_000_000) -> bytes:
    """압축하면 수십 KB지만 페이지 한 장에 chars글자를 그리는 PDF(압축 폭탄).

    가로 배율을 0(`0 Tz`)으로 두어 모든 글자가 페이지 안 한 점에 그려진다(잘려 나가지 않는다).
    """
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "x", fontname="helv")
    content = b"BT /helv 11 Tf 0 Tz 72 720 Td (" + b"A" * chars + b") Tj ET"
    document.update_stream(page.get_contents()[0], content)
    return document.tobytes(garbage=4, deflate=True)


def xobject_bomb_pdf(
    repeat: int = 5_000, invoke: bytes = b" q /fzFrm0 Do Q ", prefix: bytes = b""
) -> bytes:
    """글자 2천 개짜리 Form XObject 하나를 페이지에서 repeat번 그리는 PDF.

    스트림은 모두 작지만 그린 글자 수는 곱으로 늘어난다. invoke는 한 번 그리는 콘텐츠(같은 이름을
    `#xx`로 적거나 주석을 끼우는 등 측정을 피하려는 변형), prefix는 그 앞에 한 번 넣는 콘텐츠다.
    """
    source = pymupdf.open()
    source.new_page().insert_textbox(pymupdf.Rect(10, 10, 600, 830), "word " * 400, fontsize=6)
    document = pymupdf.open()
    page = document.new_page()
    page.show_pdf_page(page.rect, source, 0)  # 콘텐츠: " q /fzFrm0 Do Q "
    document.update_stream(page.get_contents()[0], prefix + invoke * repeat)
    return document.tobytes(garbage=4, deflate=True)


def corrupted_pdf() -> bytes:
    """PDF 시그니처로 시작하지만 본문이 깨진 파일(업로드 검증은 통과한다)."""
    return b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n" + bytes(range(256)) * 4


def empty_page_tree_pdf() -> bytes:
    """구조는 있지만 페이지가 하나도 없는 PDF."""
    return b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
