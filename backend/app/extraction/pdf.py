"""PyMuPDF로 PDF 본문을 추출한다.

세그먼트는 페이지 안의 텍스트 블록(문단) 단위다. PyMuPDF는 줄 간격과 위치로 줄을 블록으로 묶으며,
블록 안의 줄바꿈은 공백으로 이어 한 문단으로 만든다. 순서는 PDF에 기록된 순서를 따른다.

추출은 문서마다 새 자식 프로세스(spawn)에서 한다. 작은 파일이 페이지 하나에서 수 GB를 쓰게 만드는
PDF(압축 폭탄, 같은 Form XObject를 수없이 그리는 페이지)가 API 프로세스를 죽이지 않게 하고,
PyMuPDF가 스레드 안전하지 않은 문제도 피한다. 자식 프로세스에는 다음 한도를 건다.

- 벽시계 시한(PdfLimits.timeout_seconds): 넘으면 프로세스를 죽인다.
- 메모리(PdfLimits.memory_bytes): RLIMIT_AS. Linux에서 적용되고, 적용할 수 없는 OS(macOS,
  Windows)에서는 시한과 아래 측정만 막는다.
- 페이지 콘텐츠 측정(PdfLimits.page_content_bytes): 텍스트를 뽑기 전에 페이지의 콘텐츠 스트림과
  그 페이지가 그리는 Form XObject를 그린 횟수만큼 더한 크기를 잰다. 글자 하나를 그리는 데 1바이트
  이상 들므로 페이지 하나의 글자 수(와 추출에 드는 메모리)가 이 안에 든다.
- 추출한 전체 글자 수(PdfLimits.max_text_chars)
한도를 넘으면 PDF_TOO_LARGE다.
"""

import base64
import multiprocessing
import re
import zlib
from dataclasses import dataclass
from multiprocessing.connection import Connection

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
TOO_LARGE_MESSAGE = "PDF가 너무 크거나 복잡해 본문을 추출하지 않았다"
# 콘텐츠에서 Form XObject를 그리는 연산자(`/이름 Do`)
_DO = re.compile(rb"/([^\s/\[\]()<>{}%]+)\s+Do\b")
_FILTER_NAME = re.compile(r"/(\w+)")
# 크기를 직접 재지 못하는 필터(LZW, RunLength 등)는 풀어서 재되, 압축된 크기가 예산의 이 비율보다
# 큰 스트림은 풀지 않고 거부한다(RunLength는 최대 128배까지 늘어난다).
_UNMEASURED_EXPANSION = 128

# MuPDF가 손상된 파일을 고치며 stderr에 남기는 메시지를 끈다. 실패는 예외와 failure_code로 남긴다.
pymupdf.TOOLS.mupdf_display_errors(False)


@dataclass(frozen=True)
class PdfLimits:
    timeout_seconds: float = 120.0
    memory_bytes: int = 2 * 1024 * 1024 * 1024
    page_content_bytes: int = 4 * 1024 * 1024
    max_text_chars: int = 10_000_000


def _too_large() -> ExtractionError:
    return ExtractionError("PDF_TOO_LARGE", TOO_LARGE_MESSAGE)


def extract_pdf(data: bytes, limits: PdfLimits = PdfLimits()) -> ExtractedDocument:  # noqa: B008
    """PDF 바이트에서 페이지별 문단과 메타데이터(제목·작성자)를 뽑는다(자식 프로세스에서).

    암호가 필요하면 PDF_ENCRYPTED, 열 수 없거나 페이지가 없으면 PDF_INVALID, 텍스트가 하나도 없으면
    PDF_NO_TEXT, 한도를 넘으면 PDF_TOO_LARGE로 ExtractionError를 던진다.
    """
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_child_main, args=(data, limits, sender), daemon=True)
    process.start()
    sender.close()
    try:
        # 결과가 오거나, 자식이 결과 없이 끝나(파이프가 닫혀) EOF가 오면 True다.
        if not receiver.poll(limits.timeout_seconds):
            raise _too_large()
        try:
            kind, payload = receiver.recv()
        except EOFError:
            # 메모리 한도 등으로 자식이 결과를 보내지 못하고 죽었다.
            raise _too_large() from None
    finally:
        if process.is_alive():
            process.kill()
        process.join()
        receiver.close()
    if kind == "ok":
        return payload
    if kind == "failed":
        raise ExtractionError(*payload)
    raise RuntimeError(f"PDF 추출 프로세스 오류: {payload}")


def _child_main(data: bytes, limits: PdfLimits, sender: Connection) -> None:
    _limit_memory(limits.memory_bytes)
    try:
        result: tuple = ("ok", _extract_pdf(data, limits))
    except ExtractionError as exc:
        result = ("failed", (exc.code, exc.message))
    except MemoryError:
        result = ("failed", ("PDF_TOO_LARGE", TOO_LARGE_MESSAGE))
    except Exception as exc:  # 부모가 INTERNAL_ERROR로 남긴다.
        result = ("error", repr(exc))
    sender.send(result)
    sender.close()


def _limit_memory(memory_bytes: int) -> None:
    try:
        import resource
    except ImportError:  # Windows
        return
    try:
        resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
    except (ValueError, OSError):  # macOS 등 줄일 수 없는 OS
        pass


def _decoded(document: pymupdf.Document, xref: int, budget: int) -> bytes:
    """스트림을 풀되 budget바이트를 조금 넘으면 멈춘다(그보다 크다는 것만 알면 된다)."""
    data = document.xref_stream_raw(xref)
    kind, value = document.xref_get_key(xref, "Filter")
    filters = _FILTER_NAME.findall(value) if kind in ("name", "array") else []
    for name in filters:
        if name in ("FlateDecode", "Fl"):
            try:
                data = zlib.decompressobj().decompress(data, budget + 1)
            except zlib.error:
                break  # MuPDF가 읽을 수 있는지는 추출 단계에서 가린다.
        elif name in ("ASCIIHexDecode", "AHx"):
            digits = re.sub(rb"[^0-9A-Fa-f]", b"", data.split(b">", 1)[0])
            data = bytes.fromhex((digits + b"0" * (len(digits) % 2)).decode())
        elif name in ("ASCII85Decode", "A85"):
            try:
                data = base64.a85decode(data.strip().removesuffix(b"~>"))
            except ValueError:
                break
        else:
            if len(data) * _UNMEASURED_EXPANSION > budget:
                raise _too_large()
            return document.xref_stream(xref) or b""
    return data


def _page_content_bytes(document: pymupdf.Document, page: pymupdf.Page, budget: int) -> int:
    """페이지 콘텐츠와 그 페이지가 그리는 Form XObject(그린 횟수만큼, 중첩 포함)의 크기 합."""
    names: dict[int, dict[str, int]] = {}
    for xref, name, invoker, _bbox in page.get_xobjects():
        names.setdefault(invoker, {})[name] = xref
    content = b"".join(_decoded(document, xref, budget) for xref in page.get_contents())
    sizes: dict[int, int] = {}

    def size_of(content: bytes, scope: dict[str, int]) -> int:
        total = len(content)
        for match in _DO.finditer(content):
            if total > budget:
                break
            xref = scope.get(match.group(1).decode("latin-1"))
            if xref is None:
                continue
            if xref not in sizes:
                sizes[xref] = budget + 1  # 자기 자신을 그리는 순환 참조는 한도 초과로 본다.
                sizes[xref] = size_of(_decoded(document, xref, budget), names.get(xref, {}))
            total += sizes[xref]
        return total

    return size_of(content, names.get(0, {}))


def _extract_pdf(data: bytes, limits: PdfLimits) -> ExtractedDocument:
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
        chars = 0
        try:
            for page in document:
                if _page_content_bytes(document, page, limits.page_content_bytes) > (
                    limits.page_content_bytes
                ):
                    raise _too_large()
                for block in page.get_text("blocks", flags=TEXT_FLAGS):
                    if block[6] == TEXT_BLOCK and normalize_text(block[4]):
                        paragraphs.append(Paragraph(text=block[4], page_number=page.number + 1))
                        chars += len(block[4])
                if chars > limits.max_text_chars:
                    raise _too_large()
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
