"""PyMuPDF로 PDF 본문을 추출한다.

세그먼트는 페이지 안의 텍스트 블록(문단) 단위다. PyMuPDF는 줄 간격과 위치로 줄을 블록으로 묶으며,
블록 안의 줄바꿈은 공백으로 이어 한 문단으로 만든다. 순서는 PDF에 기록된 순서를 따른다.

PyMuPDF는 여러 스레드에서 동시에 쓸 수 없으므로(처리는 BackgroundTasks의 스레드에서 돈다) 한
프로세스 안에서 PDF 추출을 한 번에 하나씩 한다.
"""

import threading

import pymupdf

from app.extraction import (
    ExtractedDocument,
    ExtractionError,
    Paragraph,
    normalize_metadata,
    normalize_text,
)

# 줄 끝 하이픈으로 나뉜 단어를 잇고, 페이지 밖으로 잘린 글자는 버린다. 합자(ﬁ 등)는 풀어 쓴다.
TEXT_FLAGS = pymupdf.TEXT_DEHYPHENATE | pymupdf.TEXT_MEDIABOX_CLIP
TEXT_BLOCK = 0
_PYMUPDF_LOCK = threading.Lock()

# MuPDF가 손상된 파일을 고치며 stderr에 남기는 메시지를 끈다. 실패는 예외와 failure_code로 남긴다.
pymupdf.TOOLS.mupdf_display_errors(False)


def extract_pdf(data: bytes) -> ExtractedDocument:
    """PDF 바이트에서 페이지별 문단과 메타데이터(제목·작성자)를 뽑는다.

    암호가 필요하면 PDF_ENCRYPTED, 열 수 없거나 페이지가 없으면 PDF_INVALID, 텍스트가 하나도 없으면
    PDF_NO_TEXT로 ExtractionError를 던진다.
    """
    with _PYMUPDF_LOCK:
        return _extract_pdf(data)


def _extract_pdf(data: bytes) -> ExtractedDocument:
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except (pymupdf.FileDataError, RuntimeError, ValueError) as exc:
        raise ExtractionError("PDF_INVALID", "PDF 파일이 손상되어 열 수 없다") from exc
    with document:
        if document.needs_pass:
            raise ExtractionError(
                "PDF_ENCRYPTED", "암호가 걸린 PDF라 본문을 읽을 수 없다. 암호를 푼 파일을 올려 달라"
            )
        if document.page_count == 0:
            raise ExtractionError("PDF_INVALID", "PDF 파일이 손상되어 페이지를 읽을 수 없다")
        paragraphs: list[Paragraph] = []
        try:
            for page in document:
                for block in page.get_text("blocks", flags=TEXT_FLAGS):
                    if block[6] == TEXT_BLOCK and normalize_text(block[4]):
                        paragraphs.append(Paragraph(text=block[4], page_number=page.number + 1))
        except (pymupdf.FileDataError, RuntimeError) as exc:
            raise ExtractionError("PDF_INVALID", "PDF 파일이 손상되어 본문을 읽을 수 없다") from exc
        metadata = document.metadata or {}
    if not paragraphs:
        raise ExtractionError(
            "PDF_NO_TEXT",
            "PDF에 텍스트가 없다(스캔한 이미지 PDF는 아직 지원하지 않는다)",
        )
    return ExtractedDocument(
        paragraphs=paragraphs,
        title=normalize_metadata(metadata.get("title")),
        author=normalize_metadata(metadata.get("author")),
    )
