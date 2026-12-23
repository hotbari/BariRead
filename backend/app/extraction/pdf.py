"""PyMuPDF로 PDF 본문을 추출한다.

세그먼트는 페이지 안의 텍스트 블록(문단) 단위다. PyMuPDF는 줄 간격과 위치로 줄을 블록으로 묶으며,
블록 안의 줄바꿈은 공백으로 이어 한 문단으로 만든다. 단 경계에서 끊긴 문단은
app/extraction/merge.py가 한 페이지 안에서 다시 잇는다. 순서는 PDF에 기록된 순서를 따른다.

추출은 문서마다 새 자식 프로세스(spawn)에서 한다. 작은 파일이 페이지 하나에서 수 GB를 쓰게 만드는
PDF(압축 폭탄, 같은 Form XObject를 수없이 그리는 페이지)가 API 프로세스를 죽이지 않게 하고,
PyMuPDF가 스레드 안전하지 않은 문제도 피한다. 자식 프로세스에는 다음 한도를 건다.

- 벽시계 시한(PdfLimits.timeout_seconds): 넘으면 프로세스를 죽인다.
- 메모리(PdfLimits.memory_bytes): RLIMIT_AS. Linux에서 적용되고, 적용할 수 없는 OS(macOS,
  Windows)에서는 시한과 아래 측정만 막는다. 한도를 넘긴 할당 실패는 MemoryError나 MuPDF의
  RuntimeError(_ALLOCATION_FAILED)로 올라온다.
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
from collections.abc import Iterator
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
from app.extraction.merge import merge_block_groups

# 줄 끝 하이픈으로 나뉜 단어를 잇고, 페이지 밖으로 잘린 글자는 버린다. 합자(ﬁ 등)는 풀어 쓴다.
TEXT_FLAGS = pymupdf.TEXT_DEHYPHENATE | pymupdf.TEXT_MEDIABOX_CLIP
TEXT_BLOCK = 0
# 블록 글자(공백 제외) 중 이 비율 이상이 굵게·기울임이면 그 문단을 굵게·기울임으로 본다.
STYLE_RATIO = 0.8
TOO_LARGE_MESSAGE = "PDF가 너무 크거나 복잡해 본문을 추출하지 않았다"
# 콘텐츠 스트림 토큰(PDF 32000-1 7.2). 리터럴 문자열은 `(`만 잡고 _skip_string이 건너뛴다.
# PDF 공백 문자(실제 바이트. 정규식 문자 클래스에도 그대로 넣는다)
_WS = b"\x00\t\n\x0c\r "
_REGULAR = rb"[^" + _WS + rb"()<>\[\]{}/%]"
_TOKEN = re.compile(
    rb"[" + _WS + rb"]+"  # 공백
    rb"|%[^\r\n]*"  # 주석
    rb"|<<|>>|[\[\]{}]"  # 사전·배열
    rb"|<[^>]*>"  # 16진 문자열
    rb"|\("  # 리터럴 문자열 시작
    rb"|/" + _REGULAR + rb"*"  # 이름
    rb"|" + _REGULAR + rb"+"  # 숫자·연산자
    rb"|.",  # 짝 없는 `)`·`>` 등
    re.DOTALL,
)
_STRING_PART = re.compile(rb"\\.|[()]", re.DOTALL)
# 인라인 이미지(BI … ID 데이터 EI)의 데이터 끝
_INLINE_IMAGE_END = re.compile(rb"[" + _WS + rb"]EI(?=[" + _WS + rb"()<>\[\]{}/%]|$)")
_NAME_ESCAPE = re.compile(rb"#([0-9A-Fa-f]{2})")
_FILTER_NAME = re.compile(r"/(\w+)")
# MuPDF는 할당에 실패하면 FZ_ERROR_SYSTEM으로 "calloc (4104 x 1 bytes) failed" 등을 던지고
# PyMuPDF는 이를 RuntimeError("code=2: …")로 올린다(RLIMIT_AS를 넘긴 Linux에서 MemoryError 대신
# 이것이 온다). 크기 계산이 넘친 "… failed (overflow)"는 파일에 적힌 크기가 잘못된 것이라
# 손상으로 둔다.
_ALLOCATION_FAILED = re.compile(
    rf"code={pymupdf.mupdf.FZ_ERROR_SYSTEM}: (?:malloc|calloc|realloc) \([^)]*\) failed"
)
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


def _decode_name(raw: bytes) -> str:
    """PDF 이름의 `#xx` 이스케이프를 푼다(`Fm#30`과 `Fm0`은 같은 이름이다)."""
    return _NAME_ESCAPE.sub(lambda m: bytes([int(m.group(1), 16)]), raw).decode("latin-1")


def _skip_string(content: bytes, position: int) -> int:
    """리터럴 문자열(중첩 괄호, 역슬래시 이스케이프)을 건너뛴 위치."""
    depth = 1
    for match in _STRING_PART.finditer(content, position):
        if match.group() == b"(":
            depth += 1
        elif match.group() == b")":
            depth -= 1
            if depth == 0:
                return match.end()
    return len(content)


def _invoked_names(content: bytes) -> Iterator[str]:
    """콘텐츠 스트림에서 `Do`로 그리는 XObject 이름을 그린 순서대로 낸다.

    주석과 공백은 이름과 `Do` 사이에 있어도 건너뛰고, 문자열·인라인 이미지 데이터 안의 바이트는
    연산자로 보지 않는다(MuPDF가 해석하는 것과 같게 세야 측정을 피해 갈 수 없다).
    """
    position, operand = 0, None
    while position < len(content):
        match = _TOKEN.match(content, position)
        assert match is not None  # 마지막 대안 `.`이 어떤 바이트든 맞는다.
        token = match.group()
        position = match.end()
        if token[0] in _WS or token[0] == ord("%"):
            continue
        if token == b"(":
            position = _skip_string(content, position)
            operand = None
        elif token[0] == ord("/"):
            operand = _decode_name(token[1:])
        elif token == b"Do":
            if operand is not None:
                yield operand
            operand = None
        elif token == b"ID":
            end = _INLINE_IMAGE_END.search(content, position + 1)
            position = len(content) if end is None else end.end()
            operand = None
        else:
            operand = None


def _page_content_bytes(document: pymupdf.Document, page: pymupdf.Page, budget: int) -> int:
    """페이지 콘텐츠와 그 페이지가 그리는 Form XObject(그린 횟수만큼, 중첩 포함)의 크기 합."""
    names: dict[int, dict[str, int]] = {}
    for xref, name, invoker, _bbox in page.get_xobjects():
        names.setdefault(invoker, {})[_decode_name(name.encode("latin-1"))] = xref
    content = b"".join(_decoded(document, xref, budget) for xref in page.get_contents())
    sizes: dict[int, int] = {}

    def size_of(content: bytes, scope: dict[str, int]) -> int:
        total = len(content)
        for name in _invoked_names(content):
            if total > budget:
                break
            xref = scope.get(name)
            if xref is None:
                continue
            if xref not in sizes:
                sizes[xref] = budget + 1  # 자기 자신을 그리는 순환 참조는 한도 초과로 본다.
                sizes[xref] = size_of(_decoded(document, xref, budget), names.get(xref, {}))
            total += sizes[xref]
        return total

    return size_of(content, names.get(0, {}))


def _block_styles(page: pymupdf.Page) -> dict[int, tuple[int, int, int]]:
    """블록 번호별 (공백 제외 글자 수, 그중 굵은 글자 수, 기울인 글자 수).

    "blocks"와 같은 플래그로 읽으므로 블록 번호가 같다. 굵게·기울임은 PyMuPDF가 글꼴에서 읽은
    span 플래그를 따른다(글꼴에 정보가 없으면 둘 다 0이다).
    """
    styles: dict[int, tuple[int, int, int]] = {}
    for block in page.get_text("dict", flags=TEXT_FLAGS)["blocks"]:
        total = bold = italic = 0
        for line in block.get("lines", []):
            for span in line["spans"]:
                count = sum(1 for char in span["text"] if not char.isspace())
                total += count
                if span["flags"] & pymupdf.TEXT_FONT_BOLD:
                    bold += count
                if span["flags"] & pymupdf.TEXT_FONT_ITALIC:
                    italic += count
        styles[block["number"]] = (total, bold, italic)
    return styles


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
                blocks = [
                    block
                    for block in page.get_text("blocks", flags=TEXT_FLAGS)
                    if block[6] == TEXT_BLOCK and normalize_text(block[4])
                ]
                texts = [block[4] for block in blocks]
                chars += sum(len(text) for text in texts)
                styles = _block_styles(page)
                for text, numbers in merge_block_groups(texts):
                    counts = [styles.get(blocks[number][5], (0, 0, 0)) for number in numbers]
                    total = sum(count[0] for count in counts)
                    paragraphs.append(
                        Paragraph(
                            text=text,
                            page_number=page.number + 1,
                            bold=total > 0 and sum(c[1] for c in counts) >= STYLE_RATIO * total,
                            italic=total > 0 and sum(c[2] for c in counts) >= STYLE_RATIO * total,
                        )
                    )
                if chars > limits.max_text_chars:
                    raise _too_large()
        except (pymupdf.FileDataError, RuntimeError) as exc:
            if _ALLOCATION_FAILED.fullmatch(str(exc)):
                raise _too_large() from exc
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
