import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => {
  /** 페이지별로 PDF.js가 만드는 텍스트 레이어의 줄(span) */
  const layerLines: Record<number, string[]> = {
    1: ["Intro on the first page.", "The quick", "brown fox jumps over the lazy dog."],
    2: ["Only on page two."],
  };
  class TextLayer {
    constructor(private opts: { textContentSource: { page: number }; container: HTMLElement }) {}
    render = async () => {
      this.opts.container.replaceChildren(
        ...layerLines[this.opts.textContentSource.page].map((line) => {
          const span = document.createElement("span");
          span.textContent = line;
          return span;
        }),
      );
    };
    cancel = vi.fn();
  }
  const getPage = vi.fn(async (n: number) => ({
    getViewport: ({ scale }: { scale: number }) => ({ width: 600 * scale, height: 800 * scale }),
    render: () => ({ cancel: vi.fn(), promise: Promise.resolve() }),
    streamTextContent: () => ({ page: n }),
  }));
  const pdf = { numPages: 2, getPage, loadingTask: { destroy: vi.fn() } };
  return { TextLayer, pdf, getDocument: vi.fn(() => ({ promise: Promise.resolve(pdf) })) };
});

vi.mock("@/lib/pdfjs", () => ({
  loadPdfjs: async () => ({ getDocument: mocks.getDocument, TextLayer: mocks.TextLayer }),
}));
const documents = vi.hoisted(() => ({ fetchDocumentFile: vi.fn() }));
vi.mock("@/lib/api/documents", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/documents")>()),
  ...documents,
}));
const api = vi.hoisted(() => ({
  listAnnotations: vi.fn(),
  createAnnotation: vi.fn(),
  updateAnnotation: vi.fn(),
  deleteAnnotation: vi.fn(),
}));
vi.mock("@/lib/api/annotations", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/annotations")>()),
  ...api,
}));

import { PdfReaderNotesHarness } from "./reader-harness";
import { annotation } from "./annotation-fixtures";
import type { DocumentRead, SegmentRead } from "@/lib/api/documents";

const doc: DocumentRead = {
  id: "d1",
  title: "Book",
  author: null,
  source_url: null,
  document_type: "PDF",
  source_language: null,
  status: "READY",
  created_at: "2026-12-01T09:00:00Z",
};
const segment = (i: number, page: number, text: string): SegmentRead => ({
  id: `s${i}`,
  segment_index: i,
  page_number: page,
  original_text: text,
  translation: null,
  start_offset: null,
  end_offset: null,
});
const SEGMENTS = [
  segment(0, 1, "Intro on the first page."),
  segment(1, 1, "The quick  brown\nfox jumps over the lazy dog."),
  segment(2, 2, "Only on page two."),
];
const progress = { loaded: true, initial: null, save: vi.fn() };
const layer = () => document.querySelector<HTMLElement>(".textLayer")!;
const marks = () => Array.from(layer().querySelectorAll<HTMLElement>("mark[data-annotation-ids]"));
const markTexts = () => marks().map((m) => [m.dataset.annotationIds, m.textContent]);

/** 텍스트 레이어의 span 안 글을 고른다. 브라우저의 `Selection.toString()`처럼 줄 사이에 줄바꿈을 넣는다. */
function selectInSpans(from: [number, number], to: [number, number]) {
  const spans = Array.from(layer().children);
  const range = document.createRange();
  range.setStart(spans[from[0]].firstChild!, from[1]);
  range.setEnd(spans[to[0]].firstChild!, to[1]);
  const selection = window.getSelection()!;
  selection.removeAllRanges();
  selection.addRange(range);
  vi.spyOn(selection, "toString").mockReturnValue(
    spans
      .slice(from[0], to[0] + 1)
      .map((span, i, all) => span.textContent!.slice(i === 0 ? from[1] : 0, i === all.length - 1 ? to[1] : undefined))
      .join("\n"),
  );
  document.dispatchEvent(new Event("selectionchange"));
}

async function renderPdf(stored: ReturnType<typeof annotation>[] = [], props: { focusAnnotationId?: string | null; initialPage?: number } = {}) {
  api.listAnnotations.mockResolvedValue(stored);
  render(
    <PdfReaderNotesHarness
      document={doc}
      progress={{ ...progress, initial: props.initialPage ? { type: "pdf", page: props.initialPage } : null }}
      segments={SEGMENTS}
      focusAnnotationId={props.focusAnnotationId}
    />,
  );
  await screen.findByText("/ 2");
  await act(async () => {});
  await act(async () => {});
}

beforeEach(() => {
  Object.values(api).forEach((fn) => fn.mockReset());
  documents.fetchDocumentFile.mockResolvedValue(new Uint8Array([37, 80, 68, 70]).buffer);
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
afterEach(() => {
  window.getSelection()?.removeAllRanges();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
});

describe("PDF 텍스트 레이어의 하이라이트 표시", () => {
  it("저장한 주석의 선택 원문을 레이어에서 찾아(줄바꿈·공백이 달라도) 현재 페이지에만 칠한다", async () => {
    await renderPdf([
      annotation({ id: "a1", segment_id: "s1", selected_text: "quick  brown\nfox", start_offset: 4, end_offset: 20, color: "BLUE" }),
      annotation({ id: "a2", segment_id: "s2", selected_text: "page two", start_offset: 8, end_offset: 16 }),
    ]);

    // 레이어는 "The quick" / "brown fox jumps…" 두 span이라 mark도 두 조각이다.
    expect(markTexts()).toEqual([
      ["a1", "quick"],
      ["a1", "brown fox"],
    ]);
    expect(marks()[0].dataset.annotationColor).toBe("BLUE");
    expect(layer().textContent).toBe("Intro on the first page.The quickbrown fox jumps over the lazy dog.");
  });

  it("페이지를 넘기면 그 페이지의 주석을 칠한다", async () => {
    await renderPdf([annotation({ id: "a2", segment_id: "s2", selected_text: "page two", start_offset: 8, end_offset: 16 })]);
    expect(marks()).toEqual([]);

    await userEvent.setup().click(screen.getByRole("button", { name: "다음 페이지" }));

    await waitFor(() => expect(markTexts()).toEqual([["a2", "page two"]]));
  });

  it("세그먼트를 모르거나 위치의 글이 달라진 주석은 칠하지 않는다", async () => {
    await renderPdf([
      annotation({ id: "orphan", segment_id: null, selected_text: "quick", start_offset: 4, end_offset: 9 }),
      annotation({ id: "stale", segment_id: "s1", selected_text: "slow", start_offset: 4, end_offset: 9 }),
    ]);

    expect(marks()).toEqual([]);
  });

  it("칠한 부분을 누르면 편집 시트가 열리고, 삭제하면 표시가 사라진다", async () => {
    await renderPdf([annotation({ id: "a1", segment_id: "s1", selected_text: "quick  brown\nfox", start_offset: 4, end_offset: 20 })]);
    api.deleteAnnotation.mockResolvedValue(undefined);
    const user = userEvent.setup();

    await user.click(marks()[1]);
    const sheet = screen.getByRole("complementary", { name: "하이라이트·메모" });
    await user.click(within(sheet).getByRole("button", { name: "취소" }));
    await user.click(within(sheet).getByRole("button", { name: "삭제" }));
    await user.click(within(within(sheet).getByRole("group", { name: "삭제 확인" })).getByRole("button", { name: "삭제" }));

    expect(api.deleteAnnotation).toHaveBeenCalledWith("a1");
    await waitFor(() => expect(marks()).toEqual([]));
  });
});

describe("PDF 텍스트 레이어에서 하이라이트·메모 저장", () => {
  it("레이어에서 고른 글을 세그먼트 오프셋으로 저장하고 바로 그 자리에 칠한다", async () => {
    await renderPdf();
    api.createAnnotation.mockResolvedValue(
      annotation({ id: "new", segment_id: "s1", selected_text: "quick  brown\nfox", start_offset: 4, end_offset: 20, color: "PINK" }),
    );
    selectInSpans([1, 4], [2, 9]);

    await userEvent.setup().click(await screen.findByRole("button", { name: "분홍 하이라이트" }));

    expect(api.createAnnotation).toHaveBeenCalledWith(
      { document_id: "d1", segment_id: "s1", selected_text: "quick  brown\nfox", start_offset: 4, end_offset: 20 },
      { color: "PINK" },
    );
    await waitFor(() => expect(markTexts()).toEqual([["new", "quick"], ["new", "brown fox"]]));
  });

  it("메모 시트에서 메모를 입력해 저장한다", async () => {
    await renderPdf();
    api.createAnnotation.mockResolvedValue(annotation({ id: "n1", segment_id: "s1", selected_text: "quick", start_offset: 4, end_offset: 9, note: "중요" }));
    const user = userEvent.setup();
    selectInSpans([1, 4], [1, 9]);

    await user.click(await screen.findByRole("button", { name: "메모" }));
    await user.type(screen.getByRole("textbox", { name: "메모" }), "중요");
    await user.click(screen.getByRole("button", { name: "저장" }));

    expect(api.createAnnotation).toHaveBeenCalledWith(
      { document_id: "d1", segment_id: "s1", selected_text: "quick", start_offset: 4, end_offset: 9 },
      { color: "YELLOW", note: "중요" },
    );
    await waitFor(() => expect(marks()[0].dataset.noteEnd).toBe("true"));
  });
});

describe("메모 목록에서 넘어온 위치", () => {
  it("저장된 페이지 대신 그 주석이 있는 페이지에서 열고 그 표시로 스크롤한다", async () => {
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;

    await renderPdf([annotation({ id: "a2", segment_id: "s2", selected_text: "page two", start_offset: 8, end_offset: 16 })], {
      focusAnnotationId: "a2",
      initialPage: 1,
    });

    expect((screen.getByLabelText("페이지 번호") as HTMLInputElement).value).toBe("2");
    expect(markTexts()).toEqual([["a2", "page two"]]);
    expect(marks()[0].dataset.focused).toBe("true");
    expect(scrollIntoView).toHaveBeenCalledTimes(1);
  });

  it("주석이 없어졌거나 세그먼트를 모르면 저장된 독서 페이지에서 연다", async () => {
    await renderPdf([annotation({ id: "orphan", segment_id: null })], { focusAnnotationId: "orphan", initialPage: 2 });

    expect((screen.getByLabelText("페이지 번호") as HTMLInputElement).value).toBe("2");
  });

  it("이미 열려 있던 독서 화면(캐시)에 다른 페이지의 주석이 들어오면 그 페이지로 옮겨 그 표시로 스크롤한다", async () => {
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    api.listAnnotations.mockResolvedValue([annotation({ id: "a2", segment_id: "s2", selected_text: "page two", start_offset: 8, end_offset: 16 })]);
    const element = (id: string | null) => (
      <PdfReaderNotesHarness document={doc} progress={progress} segments={SEGMENTS} focusAnnotationId={id} />
    );
    const view = render(element(null));
    await screen.findByText("/ 2");
    await act(async () => {});
    await act(async () => {});
    expect((screen.getByLabelText("페이지 번호") as HTMLInputElement).value).toBe("1");

    view.rerender(element("a2"));
    await act(async () => {});
    await act(async () => {});

    expect((screen.getByLabelText("페이지 번호") as HTMLInputElement).value).toBe("2");
    await waitFor(() => expect(marks()[0].dataset.focused).toBe("true"));
    await act(() => new Promise<void>((resolve) => requestAnimationFrame(() => resolve())));
    expect(scrollIntoView).toHaveBeenCalled();
    expect(scrollIntoView.mock.contexts.every((target) => target === marks()[0])).toBe(true);
  });
});
