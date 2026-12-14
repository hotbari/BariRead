"""임시 진단(pdf-limit). 최종 커밋에서 지운다."""

import multiprocessing
import sys
import traceback

import pytest

from tests import pdfs


def _chain(exc: BaseException | None) -> list[str]:
    out = []
    while exc is not None:
        out.append(
            f"{type(exc).__module__}.{type(exc).__qualname__} "
            f"mro={[c.__name__ for c in type(exc).__mro__]} args={exc.args!r}\n"
            + "".join(traceback.format_tb(exc.__traceback__))
        )
        exc = exc.__cause__ or exc.__context__
    return out


def _probe(name: str, data: bytes, memory: int, page_budget: int, sender) -> None:
    import pymupdf

    from app.extraction.pdf import PdfLimits, _extract_pdf, _limit_memory

    _limit_memory(memory)
    report = [f"case={name} memory={memory}"]
    try:
        _extract_pdf(data, PdfLimits(page_content_bytes=page_budget))
        report.append("result=ok")
    except BaseException as exc:  # noqa: BLE001
        report.append("result=exception")
        report.extend(_chain(exc))
    report.append(f"warnings={pymupdf.TOOLS.mupdf_warnings()[-2000:]!r}")
    sender.send("\n".join(report))
    sender.close()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux 진단")
def test_zz_pdf_diag() -> None:
    context = multiprocessing.get_context("spawn")
    reports = []
    cases = [
        ("flate-768M", pdfs.flate_bomb_pdf(), 768 * 1024**2, 10**9),
        ("flate-512M", pdfs.flate_bomb_pdf(), 512 * 1024**2, 10**9),
        ("flate-1536M", pdfs.flate_bomb_pdf(), 1536 * 1024**2, 10**9),
        ("xobject-768M", pdfs.xobject_bomb_pdf(), 768 * 1024**2, 10**9),
        ("corrupted-768M", pdfs.corrupted_pdf(), 768 * 1024**2, 10**9),
    ]
    for name, data, memory, budget in cases:
        receiver, sender = context.Pipe(duplex=False)
        process = context.Process(target=_probe, args=(name, data, memory, budget, sender))
        process.start()
        sender.close()
        try:
            text = receiver.recv() if receiver.poll(120) else "timeout"
        except EOFError:
            text = "EOF"
        process.join(10)
        reports.append(f"{text}\nexitcode={process.exitcode}")
    raise AssertionError("\n\n=====\n".join(reports))
