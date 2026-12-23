import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const documents = vi.hoisted(() => ({ getDocument: vi.fn(), listSegments: vi.fn() }));
vi.mock("@/lib/api/documents", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/documents")>()),
  ...documents,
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
const translations = vi.hoisted(() => ({ getFullTranslation: vi.fn(), startFullTranslation: vi.fn() }));
vi.mock("@/lib/api/translations", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/translations")>()),
  ...translations,
}));
vi.mock("@/lib/api/ai", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/ai")>()),
  getAiUsage: vi.fn().mockResolvedValue({ remaining: 20, request_limit: 20 }),
}));

import { ReaderView } from "@/components/reader/reader-view";
import { TranslationToolbar } from "@/components/reader/translation-toolbar";
import type { DocumentRead, SegmentRead } from "@/lib/api/documents";
import { DocumentNotReadyError } from "@/lib/api/ai";
import { ApiError } from "@/lib/api/client";
import type { FullTranslationStatus } from "@/lib/api/translations";
import { formatResetTime } from "@/lib/format-time";
import { idleTranslation } from "./reader-harness";

const doc: DocumentRead = {
  id: "d1",
  title: "A very long title ".repeat(10),
  author: "Someone",
  source_url: "https://example.com/a",
  document_type: "WEB",
  source_language: "en",
  status: "READY",
  created_at: "2026-12-01T09:00:00Z",
};
const segment = (i: number, translation: string | null = null): SegmentRead => ({
  id: `s${i}`,
  segment_index: i,
  page_number: null,
  original_text: `Original paragraph ${i}.`,
  translation,
  start_offset: null,
  end_offset: null,
});
const status = (overrides: Partial<FullTranslationStatus> = {}): FullTranslationStatus => ({
  document_id: "d1",
  status: "NOT_STARTED",
  target_language: null,
  stop_code: null,
  resets_at: null,
  total: 2,
  done: 0,
  failed: 0,
  pending: 2,
  next_segment_index: 0,
  segments: [
    { segment_id: "s0", segment_index: 0, status: "PENDING", failure_code: null },
    { segment_id: "s1", segment_index: 1, status: "PENDING", failure_code: null },
  ],
  ...overrides,
});
const segmentStates = (...states: ("PENDING" | "DONE" | "FAILED")[]) =>
  states.map((s, i) => ({ segment_id: `s${i}`, segment_index: i, status: s, failure_code: s === "FAILED" ? "AI_TIMEOUT" : null }));

async function flush(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}
async function open() {
  render(<ReaderView documentId="d1" />);
  await flush();
}
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

beforeEach(() => {
  vi.useFakeTimers();
  [...Object.values(documents), ...Object.values(reading), ...Object.values(translations)].forEach((fn) => fn.mockReset());
  documents.getDocument.mockResolvedValue(doc);
  reading.createReadingSession.mockResolvedValue({ id: "rs1" });
  reading.getReadingPosition.mockResolvedValue(null);
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({ top: 0, height: 100 } as DOMRect);
  vi.stubGlobal("scrollBy", vi.fn());
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("문단별 전체 번역(독서 화면)", () => {
  it("기본은 원문만 보이고, 번역한 적 없으면 '전체 번역' 버튼만 있다(요청 없음)", async () => {
    documents.listSegments.mockResolvedValue({ items: [segment(0), segment(1)], total: 2 });
    translations.getFullTranslation.mockResolvedValue(status());
    await open();

    expect(screen.getByText("Original paragraph 0.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "전체 번역" }).getAttribute("aria-pressed")).toBe("false");
    expect(translations.startFullTranslation).not.toHaveBeenCalled();
  });

  it("버튼을 누르면 요청하고, 진행 상태를 읽으며, 번역된 문단부터 원문 아래에 붙는다", async () => {
    documents.listSegments.mockResolvedValue({ items: [segment(0), segment(1)], total: 2 });
    translations.getFullTranslation.mockResolvedValue(status());
    translations.startFullTranslation.mockResolvedValue(status({ status: "RUNNING" }));
    await open();

    click("전체 번역");
    await flush();
    expect(translations.startFullTranslation).toHaveBeenCalledWith({ document_id: "d1" });
    expect(screen.getByRole("button", { name: "전체 번역 숨기기" })).toBeTruthy();
    expect(screen.getByRole("progressbar", { name: "전체 번역 진행률" }).getAttribute("aria-valuenow")).toBe("0");

    // 3초 뒤 첫 문단이 번역됨 → 세그먼트를 다시 읽어 그 문단 아래에 번역이 나타난다
    translations.getFullTranslation.mockResolvedValue(status({ status: "RUNNING", done: 1, pending: 1, segments: segmentStates("DONE", "PENDING") }));
    documents.listSegments.mockResolvedValue({ items: [segment(0, "첫 문단 번역."), segment(1)], total: 2 });
    await flush(3000);

    expect(screen.getByText(/첫 문단 번역\./)).toBeTruthy();
    expect(screen.getByText("번역 중…")).toBeTruthy(); // 아직 번역 안 된 둘째 문단
    expect(screen.getByText("번역 중 1/2문단")).toBeTruthy();
    // 원문은 번역 옆에 그대로 남는다
    expect(screen.getByText("Original paragraph 0.")).toBeTruthy();
    expect(screen.getByText("Original paragraph 1.")).toBeTruthy();

    translations.getFullTranslation.mockResolvedValue(status({ status: "COMPLETED", done: 2, pending: 0, segments: segmentStates("DONE", "DONE") }));
    documents.listSegments.mockResolvedValue({ items: [segment(0, "첫 문단 번역."), segment(1, "둘째 문단 번역.")], total: 2 });
    await flush(3000);

    expect(screen.getByText(/둘째 문단 번역\./)).toBeTruthy();
    expect(screen.getByText("번역 2/2문단")).toBeTruthy();
    expect(screen.queryByRole("progressbar", { name: "전체 번역 진행률" })).toBeNull();
  });

  it("번역을 닫아도 원문은 그대로이고 다시 열 때 새 요청을 보내지 않는다(번역은 서버에 남는다)", async () => {
    documents.listSegments.mockResolvedValue({ items: [segment(0, "첫 문단 번역."), segment(1, "둘째 문단 번역.")], total: 2 });
    translations.getFullTranslation.mockResolvedValue(status({ status: "COMPLETED", done: 2, pending: 0, segments: segmentStates("DONE", "DONE") }));
    await open();

    // 이미 번역된 문서를 다시 열면 번역은 숨겨진 채이고 버튼은 '전체 번역 보기'
    expect(screen.queryByText(/첫 문단 번역\./)).toBeNull();
    click("전체 번역 보기");
    expect(screen.getAllByText(/문단 번역\./)).toHaveLength(2);

    click("전체 번역 숨기기");
    expect(screen.queryByText(/문단 번역\./)).toBeNull();
    expect(screen.getByText("Original paragraph 0.")).toBeTruthy();
    click("전체 번역 보기");
    expect(screen.getAllByText(/문단 번역\./)).toHaveLength(2);

    expect(translations.startFullTranslation).not.toHaveBeenCalled();
  });

  it("문단별로 번역을 열고 닫을 수 있다", async () => {
    documents.listSegments.mockResolvedValue({ items: [segment(0, "첫 문단 번역."), segment(1, "둘째 문단 번역.")], total: 2 });
    translations.getFullTranslation.mockResolvedValue(status({ status: "COMPLETED", done: 2, pending: 0, segments: segmentStates("DONE", "DONE") }));
    await open();

    fireEvent.click(screen.getByRole("button", { name: "2번째 문단 번역 보기" }));

    expect(screen.queryByText(/첫 문단 번역\./)).toBeNull();
    expect(screen.getByText(/둘째 문단 번역\./)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "2번째 문단 번역 닫기" }));
    expect(screen.queryByText(/둘째 문단 번역\./)).toBeNull();
  });

  it("실패한 문단에는 '다시 시도'가 있어 그 문단만 segment_ids로 다시 번역한다", async () => {
    documents.listSegments.mockResolvedValue({ items: [segment(0, "첫 문단 번역."), segment(1)], total: 2 });
    translations.getFullTranslation.mockResolvedValue(status({ status: "COMPLETED", done: 1, failed: 1, pending: 0, segments: segmentStates("DONE", "FAILED") }));
    translations.startFullTranslation.mockResolvedValue(status({ status: "RUNNING" }));
    await open();
    click("전체 번역 보기");

    expect(screen.getByText("이 문단은 번역하지 못했습니다.")).toBeTruthy();
    const retry = within(screen.getByText("이 문단은 번역하지 못했습니다.").parentElement!).getByRole("button", { name: "다시 시도" });
    fireEvent.click(retry);
    await flush();

    expect(translations.startFullTranslation).toHaveBeenCalledWith({ document_id: "d1", segment_ids: ["s1"] });
  });

  it("번역이 끝났지만 실패가 있으면 전체 실패 문단 다시 번역 버튼이 retry_failed로 요청한다", async () => {
    documents.listSegments.mockResolvedValue({ items: [segment(0, "첫 문단 번역."), segment(1)], total: 2 });
    translations.getFullTranslation.mockResolvedValue(status({ status: "COMPLETED", done: 1, failed: 1, pending: 0, segments: segmentStates("DONE", "FAILED") }));
    translations.startFullTranslation.mockResolvedValue(status({ status: "RUNNING" }));
    await open();

    expect(screen.getByText(/1개 문단은 번역하지 못했습니다/)).toBeTruthy();
    click("실패한 1개 문단 다시 번역");
    await flush();

    expect(translations.startFullTranslation).toHaveBeenCalledWith({ document_id: "d1", retry_failed: true });
  });

  it("본문이 준비되지 않은 문서에는 번역 버튼도 상태 조회도 없다", async () => {
    documents.getDocument.mockResolvedValue({ ...doc, status: "PROCESSING" });
    documents.listSegments.mockResolvedValue({ items: [], total: 0 });
    await open();

    expect(screen.queryByRole("button", { name: /번역/ })).toBeNull();
    expect(translations.getFullTranslation).not.toHaveBeenCalled();
  });

  it("긴 제목에도 문서 정보 영역이 가로로 넘치지 않도록 줄바꿈 규칙이 걸려 있다", async () => {
    documents.listSegments.mockResolvedValue({ items: [segment(0)], total: 1 });
    translations.getFullTranslation.mockResolvedValue(status());
    await open();

    expect(screen.getByRole("heading", { level: 1 }).className).toContain("[overflow-wrap:anywhere]");
    expect(screen.getByText("Original paragraph 0.").className).toContain("[overflow-wrap:anywhere]");
  });
});

describe("TranslationToolbar 상태 안내", () => {
  const withStatus = (s: Partial<FullTranslationStatus>, extra: Parameters<typeof idleTranslation>[0] = {}) =>
    idleTranslation({ status: status(s), ...extra });

  it("상태를 읽기 전에는 버튼이 비활성이다", () => {
    render(<TranslationToolbar translation={idleTranslation({ status: null })} />);

    expect((screen.getByRole("button", { name: "전체 번역 보기" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("한도 초과로 멈추면 초기화 시각을 알리고 그때까지 '이어서 번역'을 막는다", () => {
    const resetsAt = "2099-01-01T00:00:00Z";
    const translation = withStatus({ status: "PAUSED", stop_code: "AI_DAILY_LIMIT", resets_at: resetsAt, done: 1, pending: 1 });
    render(<TranslationToolbar translation={translation} />);

    const note = screen.getByRole("status");
    expect(note.textContent).toContain("오늘의 AI 사용 한도에 도달해 번역이 멈췄습니다");
    expect(note.textContent).toContain(formatResetTime(resetsAt));
    const next = screen.getByRole("button", { name: "이어서 번역" }) as HTMLButtonElement;
    expect(next.disabled).toBe(true);
  });

  it("한도 초기화 시각이 지났으면 '이어서 번역'이 요청을 보낸다", () => {
    const translation = withStatus({ status: "PAUSED", stop_code: "AI_DAILY_LIMIT", resets_at: "2020-01-01T00:00:00Z", pending: 1 });
    render(<TranslationToolbar translation={translation} />);

    fireEvent.click(screen.getByRole("button", { name: "이어서 번역" }));

    expect(translation.start).toHaveBeenCalledWith();
  });

  it("공급자 장애로 멈추면 잠시 뒤 이어서 번역하라고 안내하고 바로 이어갈 수 있다", () => {
    const translation = withStatus({ status: "PAUSED", stop_code: "AI_UNAVAILABLE", pending: 1 });
    render(<TranslationToolbar translation={translation} />);

    expect(screen.getByRole("status").textContent).toContain("AI 서비스 문제로 번역이 멈췄습니다");
    expect((screen.getByRole("button", { name: "이어서 번역" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("멈춤이 감지되면(STALLED) 이어서 번역할 수 있다", () => {
    const translation = withStatus({ status: "STALLED", done: 1, pending: 1 });
    render(<TranslationToolbar translation={translation} />);

    expect(screen.getByRole("status").textContent).toContain("번역이 멈춘 것 같습니다");
    fireEvent.click(screen.getByRole("button", { name: "이어서 번역" }));
    expect(translation.start).toHaveBeenCalled();
  });

  it("번역 요청이 실패하면 오류 문구를, 상태를 못 읽었으면 다시 불러오기를 보인다", () => {
    const failed = render(<TranslationToolbar translation={withStatus({}, { error: new DocumentNotReadyError({}) })} />);
    expect(screen.getByRole("alert").textContent).toContain("본문 처리가 끝나지 않은");
    failed.unmount();

    const translation = idleTranslation({ status: null, error: new ApiError(500, "x") });
    render(<TranslationToolbar translation={translation} />);
    expect(screen.getByRole("alert").textContent).toContain("번역 상태를 불러오지 못했습니다");
    fireEvent.click(screen.getByRole("button", { name: "다시 불러오기" }));
    expect(translation.refresh).toHaveBeenCalled();
  });

  it("터치 영역: 모든 번역 컨트롤이 44px(h-11) 이상이다", () => {
    render(<TranslationToolbar translation={withStatus({ status: "STALLED", pending: 1 })} />);

    for (const button of screen.getAllByRole("button")) expect(button.className).toContain("h-11");
  });
});
