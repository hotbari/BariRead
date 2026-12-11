import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => {
  const renders: number[] = [];
  const textLayers: { page: number }[] = [];
  const pages = new Map<number, unknown>();
  const getPage = vi.fn(async (n: number) => ({
    getViewport: ({ scale }: { scale: number }) => ({ width: 600 * scale, height: 800 * scale }),
    render: () => {
      renders.push(n);
      return { cancel: vi.fn(), promise: Promise.resolve() };
    },
    streamTextContent: () => ({ page: n }),
  }));
  const destroy = vi.fn();
  const pdf = { numPages: 5, getPage, loadingTask: { destroy } };
  class TextLayer {
    constructor(opts: { textContentSource: { page: number } }) {
      textLayers.push({ page: opts.textContentSource.page });
    }
    render = () => Promise.resolve();
    cancel = vi.fn();
  }
  const getDocument = vi.fn(() => ({ promise: Promise.resolve(pdf) }));
  return { renders, textLayers, pages, getPage, destroy, pdf, TextLayer, getDocument };
});

vi.mock("@/lib/pdfjs", () => ({
  loadPdfjs: async () => ({ getDocument: mocks.getDocument, TextLayer: mocks.TextLayer }),
}));
const fetchDocumentFile = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api/documents", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/documents")>()),
  fetchDocumentFile,
}));

import { PdfReader } from "@/components/reader/pdf-reader";
import type { ReadingProgress } from "@/hooks/use-reading-progress";
import type { DocumentRead } from "@/lib/api/documents";

const doc: DocumentRead = {
  id: "d1",
  title: "Book",
  author: null,
  source_url: null,
  document_type: "PDF",
  source_language: null,
  status: "UPLOADED",
  created_at: "2026-12-01T09:00:00Z",
};

const progressOf = (overrides: Partial<ReadingProgress> = {}): ReadingProgress => ({
  loaded: true,
  initial: null,
  save: vi.fn(),
  ...overrides,
});

beforeEach(() => {
  mocks.renders.length = 0;
  mocks.textLayers.length = 0;
  mocks.getPage.mockClear();
  mocks.destroy.mockClear();
  mocks.getDocument.mockClear();
  fetchDocumentFile.mockReset();
  fetchDocumentFile.mockResolvedValue(new Uint8Array([37, 80, 68, 70]).buffer);
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(private cb: (entries: { contentRect: { width: number } }[]) => void) {}
      observe() {
        this.cb([{ contentRect: { width: 600 } }]);
      }
      disconnect() {}
    },
  );
});

describe("PdfReader", () => {
  it("원본 PDF를 내려받아 첫 페이지를 그리고 텍스트 레이어를 만든다(status가 UPLOADED여도)", async () => {
    render(<PdfReader document={doc} progress={progressOf()} />);

    expect(await screen.findByText("/ 5")).toBeTruthy();
    await act(async () => {});

    expect(fetchDocumentFile).toHaveBeenCalledWith("d1");
    expect(mocks.getDocument).toHaveBeenCalledTimes(1);
    expect(mocks.renders).toEqual([1]);
    expect(mocks.textLayers).toEqual([{ page: 1 }]);
    expect(document.querySelector("canvas")).toBeTruthy();
    expect(document.querySelector(".textLayer")).toBeTruthy();
  });

  it("저장된 페이지에서 시작하고, 문서보다 큰 값이면 마지막 페이지로 맞춘다", async () => {
    const first = render(<PdfReader document={doc} progress={progressOf({ initial: { type: "pdf", page: 3 } })} />);
    await act(async () => {});
    expect((screen.getByLabelText("페이지 번호") as HTMLInputElement).value).toBe("3");
    expect(mocks.renders).toEqual([3]);
    first.unmount();

    render(<PdfReader document={doc} progress={progressOf({ initial: { type: "pdf", page: 99 } })} />);
    await act(async () => {});
    expect((screen.getByLabelText("페이지 번호") as HTMLInputElement).value).toBe("5");
  });

  it("저장된 위치를 읽기 전에는 페이지를 정하지 않는다", async () => {
    render(<PdfReader document={doc} progress={progressOf({ loaded: false })} />);
    await act(async () => {});

    expect(screen.getByText("PDF를 불러오는 중입니다…")).toBeTruthy();
    expect(mocks.renders).toEqual([]);
  });

  it("다음·이전·직접 입력으로 페이지를 옮기면 새 페이지를 그리고 위치를 저장 요청한다", async () => {
    const progress = progressOf();
    const user = userEvent.setup();
    render(<PdfReader document={doc} progress={progress} />);
    await screen.findByText("/ 5");

    await user.click(screen.getByRole("button", { name: "다음 페이지" }));
    expect(progress.save).toHaveBeenLastCalledWith({ type: "pdf", page: 2 });
    await user.click(screen.getByRole("button", { name: "이전 페이지" }));
    expect(progress.save).toHaveBeenLastCalledWith({ type: "pdf", page: 1 });

    const input = screen.getByLabelText("페이지 번호");
    await user.clear(input);
    await user.type(input, "4{Enter}");
    expect(progress.save).toHaveBeenLastCalledWith({ type: "pdf", page: 4 });
    expect(mocks.renders).toContain(4);
  });

  it("첫·마지막 페이지에서는 이동 버튼을 막고, 범위를 벗어난 입력은 보정한다", async () => {
    const progress = progressOf();
    const user = userEvent.setup();
    render(<PdfReader document={doc} progress={progress} />);
    await screen.findByText("/ 5");

    expect((screen.getByRole("button", { name: "이전 페이지" }) as HTMLButtonElement).disabled).toBe(true);
    const input = screen.getByLabelText("페이지 번호");
    await user.clear(input);
    await user.type(input, "40{Enter}");

    expect(progress.save).toHaveBeenLastCalledWith({ type: "pdf", page: 5 });
    expect((screen.getByRole("button", { name: "다음 페이지" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("PDF를 불러오지 못하면 오류를 안내한다", async () => {
    fetchDocumentFile.mockRejectedValue(new Error("x"));

    render(<PdfReader document={doc} progress={progressOf()} />);

    expect((await screen.findByRole("alert")).textContent).toContain("PDF 원본을 불러오지 못했습니다");
  });

  it("화면을 떠나면 PDF.js 문서를 해제한다", async () => {
    const { unmount } = render(<PdfReader document={doc} progress={progressOf()} />);
    await screen.findByText("/ 5");

    unmount();

    expect(mocks.destroy).toHaveBeenCalled();
  });
});
