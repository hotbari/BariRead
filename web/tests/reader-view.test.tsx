import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/client";

const api = vi.hoisted(() => ({ getDocument: vi.fn(), listSegments: vi.fn() }));
vi.mock("@/lib/api/documents", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/documents")>()),
  ...api,
}));
const reading = vi.hoisted(() => ({
  createReadingSession: vi.fn(),
  getReadingPosition: vi.fn(),
  updateReadingSession: vi.fn(),
}));
vi.mock("@/lib/api/reading", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/reading")>()),
  ...reading,
}));
const translations = vi.hoisted(() => ({ getFullTranslation: vi.fn() }));
vi.mock("@/lib/api/translations", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/translations")>()),
  ...translations,
}));
vi.mock("@/lib/api/ai", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/ai")>()),
  getAiUsage: vi.fn().mockRejectedValue(new Error("사용량은 이 테스트의 관심사가 아니다")),
}));
vi.mock("@/components/reader/pdf-reader", () => ({ PdfReader: () => <div>pdf-reader</div> }));

import { ReaderView } from "@/components/reader/reader-view";
import type { DocumentRead } from "@/lib/api/documents";

const doc = (overrides: Partial<DocumentRead> = {}): DocumentRead => ({
  id: "d1",
  title: "Article",
  author: "Someone",
  source_url: "https://example.com/a",
  document_type: "WEB",
  source_language: "en",
  status: "PROCESSING",
  created_at: "2026-12-01T09:00:00Z",
  ...overrides,
});

beforeEach(() => {
  vi.useFakeTimers();
  [...Object.values(api), ...Object.values(reading), ...Object.values(translations)].forEach((fn) => fn.mockReset());
  translations.getFullTranslation.mockResolvedValue({ status: "NOT_STARTED", segments: [], total: 0, done: 0, failed: 0, pending: 0 });
  api.listSegments.mockResolvedValue({ items: [], total: 0 });
  reading.createReadingSession.mockResolvedValue({ id: "s1" });
  reading.getReadingPosition.mockResolvedValue(null);
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({ top: 0, height: 100 } as DOMRect);
  vi.stubGlobal("scrollBy", vi.fn());
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

async function flush(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

describe("ReaderView", () => {
  it("문서 정보(제목·종류·상태)와 함께 처리 중 빈 상태를 보여 준다", async () => {
    api.getDocument.mockResolvedValue(doc());

    render(<ReaderView documentId="d1" />);
    await flush();

    expect(screen.getByRole("heading", { level: 1, name: "Article" })).toBeTruthy();
    expect(screen.getByText("웹")).toBeTruthy();
    expect(screen.getByText("분석 중")).toBeTruthy();
    expect(screen.getByText("본문을 분석하는 중입니다")).toBeTruthy();
    expect(screen.getByRole("link", { name: "문서 목록" }).getAttribute("href")).toBe("/documents");
  });

  it("처리가 끝나면 주기적 갱신으로 본문이 나타난다", async () => {
    api.getDocument.mockResolvedValueOnce(doc());
    render(<ReaderView documentId="d1" />);
    await flush();
    expect(screen.getByText("본문을 분석하는 중입니다")).toBeTruthy();

    api.getDocument.mockResolvedValue(doc({ status: "READY" }));
    api.listSegments.mockResolvedValue({
      items: [{ id: "s0", segment_index: 0, page_number: null, original_text: "Hello world.", translation: null, start_offset: null, end_offset: null }],
      total: 1,
    });
    await flush(5000);

    expect(screen.getByText("Hello world.")).toBeTruthy();
    expect(screen.getByText("읽을 수 있음")).toBeTruthy();
  });

  it("READY가 되면 더 이상 문서 상태를 다시 읽지 않는다", async () => {
    api.getDocument.mockResolvedValue(doc({ status: "READY" }));
    render(<ReaderView documentId="d1" />);
    await flush();

    await flush(30000);

    expect(api.getDocument).toHaveBeenCalledTimes(1);
  });

  it("문서를 열 때 독서 세션을 한 번 만든다", async () => {
    api.getDocument.mockResolvedValue(doc({ status: "READY" }));

    render(<ReaderView documentId="d1" />);
    await flush();

    expect(reading.createReadingSession).toHaveBeenCalledTimes(1);
    expect(reading.createReadingSession).toHaveBeenCalledWith("d1");
  });

  it("PDF 문서는 PDF 뷰어를 쓴다", async () => {
    api.getDocument.mockResolvedValue(doc({ document_type: "PDF", status: "UPLOADED" }));

    render(<ReaderView documentId="d1" />);
    await flush();

    expect(screen.getByText("pdf-reader")).toBeTruthy();
  });

  it("없는 문서(404)와 불러오기 실패를 구분해 안내한다", async () => {
    api.getDocument.mockRejectedValueOnce(new ApiError(404, "x"));
    const missing = render(<ReaderView documentId="nope" />);
    await flush();
    expect(screen.getByRole("alert").textContent).toContain("문서를 찾을 수 없습니다");
    missing.unmount();

    api.getDocument.mockRejectedValueOnce(new ApiError(500, "x"));
    render(<ReaderView documentId="d1" />);
    await flush();
    expect(screen.getByRole("alert").textContent).toContain("문서를 불러오지 못했습니다");
    expect(reading.createReadingSession).not.toHaveBeenCalled();
  });
});
