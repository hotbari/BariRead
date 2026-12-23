import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ listSegments: vi.fn(), createPdfDocument: vi.fn() }));
const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", async (importOriginal) => ({
  ...(await importOriginal<typeof import("next/navigation")>()),
  useRouter: () => router,
}));
vi.mock("@/lib/api/documents", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/documents")>()),
  ...api,
}));

import { WebReaderHarness as WebReader } from "./reader-harness";
import type { DocumentRead, SegmentRead } from "@/lib/api/documents";
import type { ReadingProgress } from "@/hooks/use-reading-progress";

const document_ = (overrides: Partial<DocumentRead> = {}): DocumentRead => ({
  id: "d1",
  title: "Article",
  author: null,
  source_url: "https://example.com/a",
  document_type: "WEB",
  source_language: "en",
  status: "READY",
  created_at: "2026-12-01T09:00:00Z",
  ...overrides,
});

const segment = (i: number): SegmentRead => ({
  id: `s${i}`,
  segment_index: i,
  page_number: null,
  original_text: `Paragraph ${i}.`,
  translation: null,
  start_offset: null,
  end_offset: null,
});

const progressOf = (overrides: Partial<ReadingProgress> = {}): ReadingProgress => ({
  loaded: true,
  initial: null,
  save: vi.fn(),
  ...overrides,
});

const scrollBy = vi.fn();
/** 세그먼트 i는 높이 100, 문서 맨 위에서 i*100에 놓이고 현재 스크롤은 `scrollY` */
let scrollY = 0;

beforeEach(() => {
  api.listSegments.mockReset();
  scrollBy.mockReset();
  scrollY = 0;
  vi.stubGlobal("scrollBy", scrollBy);
  vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
    cb(0);
    return 1;
  });
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
    const index = this.getAttribute("data-segment-index");
    return { top: index === null ? 0 : Number(index) * 100 - scrollY, height: 100 } as DOMRect;
  });
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("WebReader", () => {
  it("세그먼트의 원문을 세그먼트 단위로 표시한다", async () => {
    api.listSegments.mockResolvedValue({ items: [segment(0), segment(1)], total: 2 });

    render(<WebReader document={document_()} progress={progressOf()} />);

    const paragraphs = await screen.findAllByText(/Paragraph/);
    expect(paragraphs.map((p) => [p.textContent, p.closest("[data-segment-index]")?.getAttribute("data-segment-index")])).toEqual([
      ["Paragraph 0.", "0"],
      ["Paragraph 1.", "1"],
    ]);
    expect(screen.getByRole("progressbar", { name: "문서 진행률" })).toBeTruthy();
  });

  it("세그먼트가 500개를 넘으면 다음 페이지까지 이어서 불러온다", async () => {
    const first = Array.from({ length: 500 }, (_, i) => segment(i));
    api.listSegments.mockResolvedValueOnce({ items: first, total: 502 });
    api.listSegments.mockResolvedValueOnce({ items: [segment(500), segment(501)], total: 502 });

    render(<WebReader document={document_()} progress={progressOf()} />);

    expect(await screen.findByText("Paragraph 501.")).toBeTruthy();
    expect(api.listSegments.mock.calls.map(([, opts]) => opts)).toEqual([
      { limit: 500, offset: 0 },
      { limit: 500, offset: 500 },
    ]);
  });

  it.each([
    ["UPLOADED", "본문 추출을 기다리고 있습니다"],
    ["PROCESSING", "본문을 분석하는 중입니다"],
    ["FAILED", "본문을 가져오지 못했습니다"],
    ["READY", "표시할 본문이 없습니다"],
  ] as const)("세그먼트가 없고 status가 %s면 그 상태를 안내한다", async (status, message) => {
    api.listSegments.mockResolvedValue({ items: [], total: 0 });

    render(<WebReader document={document_({ status })} progress={progressOf()} />);

    expect(await screen.findByText(message)).toBeTruthy();
    expect(screen.getByRole("link", { name: "원본 페이지 열기" }).getAttribute("href")).toBe("https://example.com/a");
  });

  it("사이트가 수집을 막아 실패한 문서는 사유와 PDF 안내를 보이고, PDF를 올리면 새 문서로 옮긴다", async () => {
    api.listSegments.mockResolvedValue({ items: [], total: 0 });
    api.createPdfDocument.mockResolvedValue({ ...document_(), id: "p1", document_type: "PDF" });

    render(<WebReader document={document_({ status: "FAILED", failure_code: "ROBOTS_DISALLOWED" })} progress={progressOf()} />);

    expect(await screen.findByText("이 사이트는 자동으로 글을 가져가는 것을 막고 있습니다.")).toBeTruthy();
    const guide = screen.getByRole("region", { name: "PDF로 저장해 읽기" });
    const file = new File(["%PDF-1.4"], "a.pdf", { type: "application/pdf" });
    await act(async () => {
      fireEvent.change(guide.querySelector('input[type="file"]')!, { target: { files: [file] } });
    });

    expect(api.createPdfDocument).toHaveBeenCalledWith(file);
    expect(router.push).toHaveBeenCalledWith("/documents/p1");
  });

  it("알 수 없는 status라도 빈 상태로 깨지지 않는다", async () => {
    api.listSegments.mockResolvedValue({ items: [], total: 0 });

    render(<WebReader document={document_({ status: "ARCHIVED" as DocumentRead["status"] })} progress={progressOf()} />);

    expect(await screen.findByText("표시할 본문이 없습니다")).toBeTruthy();
  });

  it("세그먼트를 불러오지 못하면 오류를 안내한다", async () => {
    api.listSegments.mockRejectedValue(new Error("x"));

    render(<WebReader document={document_()} progress={progressOf()} />);

    expect((await screen.findByRole("alert")).textContent).toContain("본문을 불러오지 못했습니다");
  });

  it("저장된 위치가 있으면 그 세그먼트의 비율 지점으로 스크롤해 복원한다", async () => {
    api.listSegments.mockResolvedValue({ items: [0, 1, 2, 3].map(segment), total: 4 });
    const progress = progressOf({ initial: { type: "web", segment_index: 2, offset_ratio: 0.5 } });

    render(<WebReader document={document_()} progress={progress} />);
    await screen.findByText("Paragraph 3.");

    // 세그먼트 2는 top 200, 높이 100 → 지점 250, 기준선 24 → 226만큼 내린다
    expect(scrollBy).toHaveBeenCalledTimes(1);
    expect(scrollBy).toHaveBeenCalledWith(0, 226);
  });

  it("저장된 위치가 세그먼트 수를 넘으면 마지막 세그먼트로 복원한다", async () => {
    api.listSegments.mockResolvedValue({ items: [segment(0), segment(1)], total: 2 });
    const progress = progressOf({ initial: { type: "web", segment_index: 40, offset_ratio: 0 } });

    render(<WebReader document={document_()} progress={progress} />);
    await screen.findByText("Paragraph 1.");

    expect(scrollBy).toHaveBeenCalledWith(0, 100 - 24);
  });

  it("저장된 위치를 읽기 전에는 본문을 그리지 않는다(스크롤이 튀지 않도록)", async () => {
    api.listSegments.mockResolvedValue({ items: [segment(0)], total: 1 });

    render(<WebReader document={document_()} progress={progressOf({ loaded: false })} />);
    await act(async () => {});

    expect(screen.queryByText("Paragraph 0.")).toBeNull();
    expect(scrollBy).not.toHaveBeenCalled();
  });

  it("PDF 위치가 저장돼 있어도 웹 문서는 복원 스크롤을 하지 않는다", async () => {
    api.listSegments.mockResolvedValue({ items: [segment(0), segment(1)], total: 2 });

    render(<WebReader document={document_()} progress={progressOf({ initial: { type: "pdf", page: 3 } })} />);
    await screen.findByText("Paragraph 1.");

    expect(scrollBy).not.toHaveBeenCalled();
  });

  it("스크롤하면 화면에 걸친 세그먼트 인덱스와 비율을 저장 요청한다", async () => {
    api.listSegments.mockResolvedValue({ items: [0, 1, 2, 3].map(segment), total: 4 });
    const progress = progressOf();
    render(<WebReader document={document_()} progress={progress} />);
    await screen.findByText("Paragraph 3.");

    scrollY = 174; // 기준선 24 → 문서 지점 198 = 세그먼트 1의 98%
    act(() => {
      fireEvent.scroll(window);
    });

    expect(progress.save).toHaveBeenLastCalledWith({ type: "web", segment_index: 1, offset_ratio: 0.98 });
  });

  it("복원하기 전의 처음 렌더링에서는 위치를 저장하지 않는다", async () => {
    api.listSegments.mockResolvedValue({ items: [segment(0), segment(1)], total: 2 });
    const progress = progressOf();

    render(<WebReader document={document_()} progress={progress} />);
    await screen.findByText("Paragraph 1.");

    expect(progress.save).not.toHaveBeenCalled();
  });
});
