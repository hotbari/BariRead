import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ getFullTranslation: vi.fn(), startFullTranslation: vi.fn() }));
vi.mock("@/lib/api/translations", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/translations")>()),
  ...api,
}));

import { useFullTranslation } from "@/hooks/use-full-translation";
import { ApiError } from "@/lib/api/client";
import type { FullTranslationStatus } from "@/lib/api/translations";

const status = (overrides: Partial<FullTranslationStatus> = {}): FullTranslationStatus => ({
  document_id: "d1",
  status: "NOT_STARTED",
  target_language: null,
  stop_code: null,
  resets_at: null,
  total: 3,
  done: 0,
  failed: 0,
  pending: 3,
  next_segment_index: 0,
  segments: [
    { segment_id: "s0", segment_index: 0, status: "PENDING", failure_code: null },
    { segment_id: "s1", segment_index: 1, status: "PENDING", failure_code: null },
    { segment_id: "s2", segment_index: 2, status: "PENDING", failure_code: null },
  ],
  ...overrides,
});

async function flush(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}
function setup(enabled = true) {
  const onProgress = vi.fn();
  const hook = renderHook(() => useFullTranslation("d1", enabled, onProgress));
  return { onProgress, ...hook };
}

beforeEach(() => {
  vi.useFakeTimers();
  Object.values(api).forEach((fn) => fn.mockReset());
});
afterEach(() => {
  vi.useRealTimers();
  Object.defineProperty(document, "visibilityState", { configurable: true, value: "visible" });
});

describe("useFullTranslation", () => {
  it("문서를 열 때 진행 상태만 읽고 번역은 요청하지 않으며, 번역은 기본으로 숨겨 둔다", async () => {
    api.getFullTranslation.mockResolvedValue(status());
    const { result } = setup();
    await flush();

    expect(api.getFullTranslation).toHaveBeenCalledWith("d1");
    expect(api.startFullTranslation).not.toHaveBeenCalled();
    expect(result.current.showAll).toBe(false);
    expect(result.current.isOpen("s0")).toBe(false);
  });

  it("본문이 준비되지 않은 문서(enabled=false)는 상태도 읽지 않는다", async () => {
    setup(false);
    await flush();

    expect(api.getFullTranslation).not.toHaveBeenCalled();
  });

  it("아직 번역하지 않은 문서에서 전체 번역을 켜면 한 번 요청하고 번역을 보이게 한다", async () => {
    api.getFullTranslation.mockResolvedValue(status());
    api.startFullTranslation.mockResolvedValue(status({ status: "RUNNING" }));
    const { result } = setup();
    await flush();

    act(() => result.current.toggleAll());
    await flush();

    expect(api.startFullTranslation).toHaveBeenCalledTimes(1);
    expect(api.startFullTranslation).toHaveBeenCalledWith({ document_id: "d1" });
    expect(result.current.showAll).toBe(true);
    expect(result.current.isOpen("s1")).toBe(true);
    expect(result.current.status?.status).toBe("RUNNING");
  });

  it("진행 중에는 3초마다 상태를 읽고, 번역된 문단이 늘면 알리고, 끝나면 읽기를 멈춘다", async () => {
    api.getFullTranslation.mockResolvedValueOnce(status());
    api.startFullTranslation.mockResolvedValue(status({ status: "RUNNING" }));
    const { result, onProgress } = setup();
    await flush();
    act(() => result.current.toggleAll());
    await flush();
    api.getFullTranslation.mockClear();

    api.getFullTranslation.mockResolvedValue(status({ status: "RUNNING", done: 1, pending: 2 }));
    await flush(3000);
    expect(api.getFullTranslation).toHaveBeenCalledTimes(1);
    expect(onProgress).toHaveBeenCalledTimes(1);

    api.getFullTranslation.mockResolvedValue(status({ status: "RUNNING", done: 1, pending: 2 }));
    await flush(3000);
    expect(onProgress).toHaveBeenCalledTimes(1); // 늘지 않았으면 알리지 않는다

    api.getFullTranslation.mockResolvedValue(status({ status: "COMPLETED", done: 3, pending: 0 }));
    await flush(3000);
    expect(onProgress).toHaveBeenCalledTimes(2);
    expect(result.current.status?.status).toBe("COMPLETED");

    api.getFullTranslation.mockClear();
    await flush(30000);
    expect(api.getFullTranslation).not.toHaveBeenCalled();
  });

  it("탭이 숨겨지면 진행 상태 읽기를 멈추고 다시 보이면 곧바로 읽는다", async () => {
    api.getFullTranslation.mockResolvedValue(status({ status: "RUNNING", done: 1, pending: 2 }));
    setup();
    await flush();
    api.getFullTranslation.mockClear();

    Object.defineProperty(document, "visibilityState", { configurable: true, value: "hidden" });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await flush(15000);
    expect(api.getFullTranslation).not.toHaveBeenCalled();

    Object.defineProperty(document, "visibilityState", { configurable: true, value: "visible" });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await flush();
    expect(api.getFullTranslation).toHaveBeenCalledTimes(1);
  });

  it("이미 번역된 문서는 전체 번역을 켜도 요청하지 않고 보이기·숨기기만 바꾼다", async () => {
    api.getFullTranslation.mockResolvedValue(status({ status: "COMPLETED", done: 3, pending: 0 }));
    const { result } = setup();
    await flush();

    act(() => result.current.toggleAll());
    expect(result.current.showAll).toBe(true);
    act(() => result.current.toggleAll());
    expect(result.current.showAll).toBe(false);

    expect(api.startFullTranslation).not.toHaveBeenCalled();
  });

  it("문단별로 열고 닫을 수 있고, 전체 토글은 문단별 설정을 초기화한다", async () => {
    api.getFullTranslation.mockResolvedValue(status({ status: "COMPLETED" }));
    const { result } = setup();
    await flush();

    act(() => result.current.toggleSegment("s1"));
    expect([result.current.isOpen("s0"), result.current.isOpen("s1")]).toEqual([false, true]);
    act(() => result.current.toggleAll());
    expect([result.current.isOpen("s0"), result.current.isOpen("s1")]).toEqual([true, true]);
    act(() => result.current.toggleSegment("s1"));
    expect([result.current.isOpen("s0"), result.current.isOpen("s1")]).toEqual([true, false]);
    act(() => result.current.toggleAll());
    expect([result.current.isOpen("s0"), result.current.isOpen("s1")]).toEqual([false, false]);
  });

  it("여러 문단을 한 번에 열고 닫으며(전체 표시 중에도), 요청은 보내지 않는다", async () => {
    api.getFullTranslation.mockResolvedValue(status({ status: "COMPLETED" }));
    const { result } = setup();
    await flush();
    const opened = () => ["s0", "s1", "s2"].map((id) => result.current.isOpen(id));

    act(() => result.current.setOpen(["s0", "s1"], true));
    expect(opened()).toEqual([true, true, false]);
    act(() => result.current.setOpen(["s0", "s1"], false));
    expect(opened()).toEqual([false, false, false]);
    act(() => result.current.toggleAll());
    act(() => result.current.setOpen(["s1"], false));
    expect(opened()).toEqual([true, false, true]);
    act(() => result.current.setOpen(["s1"], true));
    expect(opened()).toEqual([true, true, true]);
    expect(api.startFullTranslation).not.toHaveBeenCalled();
  });

  it("실패한 문단 다시 번역은 retry_failed로, 문단 하나는 segment_ids로 요청한다", async () => {
    api.getFullTranslation.mockResolvedValue(status({ status: "COMPLETED", failed: 1 }));
    api.startFullTranslation.mockResolvedValue(status({ status: "RUNNING" }));
    const { result } = setup();
    await flush();

    act(() => result.current.start({ retryFailed: true }));
    await flush();
    act(() => result.current.start({ segmentIds: ["s2"] }));
    await flush();

    expect(api.startFullTranslation.mock.calls.map(([body]) => body)).toEqual([
      { document_id: "d1", retry_failed: true },
      { document_id: "d1", segment_ids: ["s2"] },
    ]);
  });

  it("다른 곳에서 이미 진행 중(409)이면 오류로 보이지 않고 진행 상태를 따라간다", async () => {
    api.getFullTranslation.mockResolvedValueOnce(status());
    api.startFullTranslation.mockRejectedValue(new ApiError(409, "x"));
    const { result } = setup();
    await flush();

    api.getFullTranslation.mockResolvedValue(status({ status: "RUNNING", done: 1, pending: 2 }));
    act(() => result.current.start());
    await flush();

    expect(result.current.error).toBeNull();
    expect(result.current.status?.status).toBe("RUNNING");
  });

  it("요청이 실패하면 오류를 담고, 상태를 읽지 못하면 status는 null로 둔다", async () => {
    api.getFullTranslation.mockRejectedValue(new ApiError(500, "x"));
    const { result } = setup();
    await flush();

    expect(result.current.status).toBeNull();
    expect(result.current.error).toBeInstanceOf(ApiError);

    api.getFullTranslation.mockResolvedValue(status());
    act(() => result.current.refresh());
    await flush();
    expect(result.current.error).toBeNull();
    expect(result.current.status?.status).toBe("NOT_STARTED");
  });
});
