import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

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

import { idleAnalysis, idleTranslation, PdfReaderHarness as PdfReader } from "./reader-harness";
import type { FullTranslationController } from "@/hooks/use-full-translation";
import type { ReadingProgress } from "@/hooks/use-reading-progress";
import type { DocumentRead, SegmentRead } from "@/lib/api/documents";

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

describe("PdfReader 텍스트 선택·문단 번역", () => {
  const segment = (i: number, page: number, text: string, translation: string | null = null): SegmentRead => ({
    id: `s${i}`,
    segment_index: i,
    page_number: page,
    original_text: text,
    translation,
    start_offset: null,
    end_offset: null,
  });
  const segments = [
    segment(0, 1, "Intro on the first page."),
    segment(1, 1, "The quick  brown\nfox jumps over the lazy dog."),
    segment(2, 2, "Only on page two."),
  ];

  /** PDF.js 텍스트 레이어처럼 줄마다 따로 쪼갠 span을 넣고 그 안의 글을 고른다 */
  function selectInLayer(lines: string[], from: [number, number], to: [number, number]) {
    const layer = document.querySelector(".textLayer")!;
    layer.replaceChildren(
      ...lines.map((line) => {
        const span = document.createElement("span");
        span.textContent = line;
        return span;
      }),
    );
    const range = document.createRange();
    range.setStart(layer.children[from[0]].firstChild!, from[1]);
    range.setEnd(layer.children[to[0]].firstChild!, to[1]);
    const selection = window.getSelection()!;
    selection.removeAllRanges();
    selection.addRange(range);
    // 브라우저의 Selection.toString()은 줄 사이에 줄바꿈을 넣는다.
    vi.spyOn(selection, "toString").mockReturnValue(
      lines.slice(from[0], to[0] + 1).map((line, i, all) => line.slice(i === 0 ? from[1] : 0, i === all.length - 1 ? to[1] : undefined)).join("\n"),
    );
    document.dispatchEvent(new Event("selectionchange"));
  }

  afterEach(() => {
    window.getSelection()?.removeAllRanges();
    vi.restoreAllMocks();
  });

  it("텍스트 레이어에서 고른 글을 현재 페이지의 세그먼트에서 찾아 오프셋과 함께 분석을 요청한다", async () => {
    const analysis = idleAnalysis();
    const user = userEvent.setup();
    render(<PdfReader document={doc} progress={progressOf()} segments={segments} analysis={analysis} translation={idleTranslation()} />);
    await screen.findByText("/ 5");
    await act(async () => {});

    selectInLayer(["The quick", "brown fox jumps"], [0, 4], [1, 9]);
    const bar = await screen.findByRole("toolbar", { name: "선택 영역 작업" });
    expect(Array.from(bar.querySelectorAll("button"))
        .filter((b) => !b.closest('[role="group"]'))
        .map((b) => b.textContent)).toEqual(["문장 분석", "번역"]);
    expect(analysis.run).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "문장 분석" }));

    // original_text의 "quick  brown\nfox": 공백 두 칸·줄바꿈이 달라도 서버 원문 위치로 보낸다.
    expect(analysis.run).toHaveBeenCalledWith({
      kind: "sentence",
      selection: expect.objectContaining({ segmentId: "s1", text: "quick  brown\nfox", startOffset: 4, endOffset: 20 }),
    });
  });

  it("한 단어를 고르면 단어 분석을 제공한다", async () => {
    render(<PdfReader document={doc} progress={progressOf()} segments={segments} analysis={idleAnalysis()} translation={idleTranslation()} />);
    await screen.findByText("/ 5");
    await act(async () => {});

    selectInLayer(["The quick brown fox"], [0, 4], [0, 9]);

    const bar = await screen.findByRole("toolbar");
    expect(Array.from(bar.querySelectorAll("button"))
        .filter((b) => !b.closest('[role="group"]'))
        .map((b) => b.textContent)).toEqual(["단어 분석"]);
  });

  it("현재 페이지 세그먼트에 없는 글(다른 페이지의 글)은 액션 바를 띄우지 않는다", async () => {
    render(<PdfReader document={doc} progress={progressOf()} segments={segments} analysis={idleAnalysis()} translation={idleTranslation()} />);
    await screen.findByText("/ 5");
    await act(async () => {});

    selectInLayer(["Only on page two."], [0, 0], [0, 4]);
    await new Promise((r) => setTimeout(r, 400));

    expect(screen.queryByRole("toolbar")).toBeNull();
  });

  it("번역이 없으면 문단 목록을 만들지 않고, 번역이 있으면 페이지 아래에 원문 문단과 번역을 짝지어 보여 준다", async () => {
    const translated = [segment(0, 1, "Intro on the first page.", "첫 페이지 소개."), segments[1], segments[2]];
    const plain = render(<PdfReader document={doc} progress={progressOf()} segments={segments} analysis={idleAnalysis()} translation={idleTranslation()} />);
    await screen.findByText("/ 5");
    expect(screen.queryByRole("region", { name: "이 페이지의 문단 번역" })).toBeNull();
    plain.unmount();

    render(
      <PdfReader
        document={doc}
        progress={progressOf()}
        segments={translated}
        analysis={idleAnalysis()}
        translation={idleTranslation({ showAll: true, isOpen: () => true })}
      />,
    );
    await screen.findByText("/ 5");

    const list = screen.getByRole("region", { name: "이 페이지의 문단 번역" });
    expect(list.textContent).toContain("Intro on the first page.");
    expect(list.textContent).toContain("첫 페이지 소개.");
    expect(list.textContent).not.toContain("Only on page two."); // 다른 페이지 문단
  });

  describe("이 페이지만 번역 버튼", () => {
    const pageOne = [segment(0, 1, "Intro on the first page.", "첫 페이지 소개."), segments[1], segments[2]];
    const completed = { status: "COMPLETED" } as FullTranslationController["status"];

    it("이 페이지 문단을 한 번에 열고, 번역이 없는 문단만 segment_ids로 요청한다", async () => {
      const translation = idleTranslation({ status: completed });
      const user = userEvent.setup();
      render(<PdfReader document={doc} progress={progressOf()} segments={pageOne} analysis={idleAnalysis()} translation={translation} />);
      await screen.findByText("/ 5");

      const button = screen.getByRole("button", { name: "이 페이지만 번역" });
      expect(button.getAttribute("aria-pressed")).toBe("false");
      await user.click(button);

      expect(translation.setOpen).toHaveBeenCalledWith(["s0", "s1"], true);
      expect(translation.start).toHaveBeenCalledWith({ segmentIds: ["s1"] });
    });

    it("이 페이지 문단이 모두 열려 있으면 눌림 상태이고, 누르면 닫기만 한다", async () => {
      const translation = idleTranslation({ status: completed, isOpen: (id) => id !== "s2" });
      const user = userEvent.setup();
      render(<PdfReader document={doc} progress={progressOf()} segments={pageOne} analysis={idleAnalysis()} translation={translation} />);
      await screen.findByText("/ 5");

      const button = screen.getByRole("button", { name: "이 페이지만 번역" });
      expect(button.getAttribute("aria-pressed")).toBe("true");
      await user.click(button);

      expect(translation.setOpen).toHaveBeenCalledWith(["s0", "s1"], false);
      expect(translation.start).not.toHaveBeenCalled();
    });

    it("전체 번역이 진행 중이면 새로 요청하지 않고 열기만 한다", async () => {
      const translation = idleTranslation({ status: { status: "RUNNING" } as FullTranslationController["status"] });
      const user = userEvent.setup();
      render(<PdfReader document={doc} progress={progressOf()} segments={pageOne} analysis={idleAnalysis()} translation={translation} />);
      await screen.findByText("/ 5");

      await user.click(screen.getByRole("button", { name: "이 페이지만 번역" }));

      expect(translation.setOpen).toHaveBeenCalledWith(["s0", "s1"], true);
      expect(translation.start).not.toHaveBeenCalled();
    });

    it("번역 상태를 읽기 전에는 누를 수 없고, 이 페이지에 문단이 없으면 버튼이 없다", async () => {
      const first = render(<PdfReader document={doc} progress={progressOf()} segments={pageOne} analysis={idleAnalysis()} translation={idleTranslation()} />);
      await screen.findByText("/ 5");
      expect((screen.getByRole("button", { name: "이 페이지만 번역" }) as HTMLButtonElement).disabled).toBe(true);
      first.unmount();

      render(<PdfReader document={doc} progress={progressOf()} segments={[segments[2]]} analysis={idleAnalysis()} translation={idleTranslation({ status: completed })} />);
      await screen.findByText("/ 5");
      expect(screen.queryByRole("button", { name: "이 페이지만 번역" })).toBeNull();
    });
  });

  it("번역 슬롯이 주어지면(PC 우측 패널) 문단 번역을 페이지 아래 대신 그 슬롯에 그린다", async () => {
    const translated = [segment(0, 1, "Intro on the first page.", "첫 페이지 소개."), segments[1], segments[2]];
    const slot = document.createElement("div");
    document.body.appendChild(slot);
    const view = render(
      <PdfReader
        document={doc}
        progress={progressOf()}
        segments={translated}
        analysis={idleAnalysis()}
        translation={idleTranslation({ showAll: true, isOpen: () => true })}
        translationSlot={slot}
      />,
    );
    await screen.findByText("/ 5");

    expect(slot.textContent).toContain("첫 페이지 소개.");
    expect(view.container.textContent).not.toContain("첫 페이지 소개.");
    slot.remove();
  });

  it("원문 문단이 굵게·기울임이면 번역문과 원문 발췌도 같은 서식으로 보인다", async () => {
    const styled = [
      { ...segment(0, 1, "A Bold Heading", "굵은 제목"), bold: true },
      { ...segment(1, 1, "Quoted aside.", "인용한 말."), italic: true },
      segment(2, 1, "Plain text.", "보통 문장."),
    ];
    render(
      <PdfReader
        document={doc}
        progress={progressOf()}
        segments={styled}
        analysis={idleAnalysis()}
        translation={idleTranslation({ showAll: true, isOpen: () => true })}
      />,
    );
    await screen.findByText("/ 5");

    expect(screen.getByText("굵은 제목").className).toContain("font-semibold");
    expect(screen.getByText("A Bold Heading").className).toContain("font-semibold");
    expect(screen.getByText("인용한 말.").className).toContain("italic");
    expect(screen.getByText("보통 문장.").className).not.toMatch(/font-semibold|italic/);
  });
});
