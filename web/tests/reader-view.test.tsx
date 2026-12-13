import { act, fireEvent, render, screen } from "@testing-library/react";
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
const annotations = vi.hoisted(() => ({ listAnnotations: vi.fn() }));
vi.mock("@/lib/api/annotations", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/annotations")>()),
  ...annotations,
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
  [...Object.values(api), ...Object.values(reading), ...Object.values(translations), ...Object.values(annotations)].forEach((fn) => fn.mockReset());
  annotations.listAnnotations.mockResolvedValue([]);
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

  describe("하이라이트·메모", () => {
    const readySegments = {
      items: [{ id: "s0", segment_index: 0, page_number: null, original_text: "Hello world.", translation: null, start_offset: null, end_offset: null }],
      total: 1,
    };

    it("문서의 주석을 읽어 오고, 이 문서의 메모 목록으로 가는 링크를 둔다", async () => {
      api.getDocument.mockResolvedValue(doc({ status: "READY" }));
      api.listSegments.mockResolvedValue(readySegments);

      render(<ReaderView documentId="d1" />);
      await flush();

      expect(annotations.listAnnotations).toHaveBeenCalledWith("d1");
      const link = screen.getByRole("link", { name: "이 문서의 하이라이트·메모" });
      expect(link.getAttribute("href")).toBe("/documents/d1/notes");
      expect(link.className).toContain("min-h-11");
    });

    it("주석을 읽지 못하면 알리고 다시 시도할 수 있으며, 본문은 그대로 읽을 수 있다", async () => {
      api.getDocument.mockResolvedValue(doc({ status: "READY" }));
      api.listSegments.mockResolvedValue(readySegments);
      annotations.listAnnotations.mockRejectedValueOnce(new ApiError(500, "x"));

      render(<ReaderView documentId="d1" />);
      await flush();

      expect(screen.getByRole("alert").textContent).toContain("하이라이트와 메모를 불러오지 못했습니다");
      expect(screen.getByText("Hello world.")).toBeTruthy();

      fireEvent.click(screen.getByRole("button", { name: "다시 시도" }));
      await flush();

      expect(annotations.listAnnotations).toHaveBeenCalledTimes(2);
      expect(screen.queryByRole("alert")).toBeNull();
    });

    it("메모 목록에서 넘어왔는데 그 주석의 세그먼트를 알 수 없으면(재처리) 원문 위치를 찾을 수 없다고 안내하고 저장된 위치로 연다", async () => {
      api.getDocument.mockResolvedValue(doc({ status: "READY" }));
      api.listSegments.mockResolvedValue(readySegments);
      annotations.listAnnotations.mockResolvedValue([
        { id: "a1", document_id: "d1", segment_id: null, annotation_type: "NOTE", selected_text: "old", start_offset: 0, end_offset: 3, color: "YELLOW", note: "x", created_at: "2026-12-13T09:00:00Z" },
      ]);

      render(<ReaderView documentId="d1" focusAnnotationId="a1" />);
      await flush();

      expect(screen.getByRole("status").textContent).toContain("원문 위치를 찾을 수 없습니다");
      expect(screen.getByText("Hello world.")).toBeTruthy();
    });

    it("넘어온 주석이 목록에 없어도(이미 삭제) 같은 안내를 한다", async () => {
      api.getDocument.mockResolvedValue(doc({ status: "READY" }));
      api.listSegments.mockResolvedValue(readySegments);

      render(<ReaderView documentId="d1" focusAnnotationId="gone" />);
      await flush();

      expect(screen.getByRole("status").textContent).toContain("원문 위치를 찾을 수 없습니다");
    });
  });
});
