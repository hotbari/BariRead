import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ analyzeWord: vi.fn(), analyzeSentence: vi.fn(), translateSelection: vi.fn() }));
vi.mock("@/lib/api/ai", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/ai")>()),
  analyzeWord: api.analyzeWord,
  analyzeSentence: api.analyzeSentence,
}));
vi.mock("@/lib/api/translations", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/translations")>()),
  translateSelection: api.translateSelection,
}));

import { useAnalysis, type AnalysisTarget } from "@/hooks/use-analysis";
import { AiBusyError } from "@/lib/api/ai";
import type { SegmentSelection } from "@/lib/selection";

const selection = (overrides: Partial<SegmentSelection> = {}): SegmentSelection => ({
  segmentId: "s1",
  text: "river",
  startOffset: 3,
  endOffset: 8,
  kind: "word",
  clipped: false,
  tooLong: false,
  ...overrides,
});
const word = (overrides: Partial<SegmentSelection> = {}): AnalysisTarget => ({ kind: "word", selection: selection(overrides) });

/** 호출마다 직접 이행·거부할 수 있는 약속 */
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

beforeEach(() => {
  Object.values(api).forEach((fn) => fn.mockReset());
});

describe("useAnalysis", () => {
  it("종류에 맞는 API를 문서·세그먼트·선택·코드 포인트 오프셋으로 호출한다", async () => {
    api.analyzeWord.mockResolvedValue({ lemma: "river" });
    api.analyzeSentence.mockResolvedValue({ translation: "t" });
    api.translateSelection.mockResolvedValue({ translated_text: "t" });
    const { result } = renderHook(() => useAnalysis("d1"));

    await act(async () => result.current.run(word()));
    await act(async () => result.current.run({ kind: "sentence", selection: selection({ kind: "sentence" }) }));
    await act(async () => result.current.run({ kind: "translation", selection: selection({ kind: "paragraph" }) }));

    const body = { document_id: "d1", segment_id: "s1", selected_text: "river", start_offset: 3, end_offset: 8 };
    expect(api.analyzeWord).toHaveBeenCalledWith(body, { signal: expect.any(AbortSignal) });
    expect(api.analyzeSentence).toHaveBeenCalledWith(body, { signal: expect.any(AbortSignal) });
    expect(api.translateSelection).toHaveBeenCalledWith(body, { signal: expect.any(AbortSignal) });
  });

  it("run 전에는 요청하지 않고, 요청하면 loading → success로 바뀐다", async () => {
    const pending = deferred<unknown>();
    api.analyzeWord.mockReturnValue(pending.promise);
    const { result } = renderHook(() => useAnalysis("d1"));
    expect(result.current.state.phase).toBe("idle");
    expect(api.analyzeWord).not.toHaveBeenCalled();

    act(() => result.current.run(word()));
    expect(result.current.state.phase).toBe("loading");

    await act(async () => pending.resolve({ lemma: "river" }));
    expect(result.current.state).toMatchObject({ phase: "success", result: { kind: "word", data: { lemma: "river" } } });
  });

  it("같은 요청이 진행 중이면 다시 눌러도 무시한다", () => {
    api.analyzeWord.mockReturnValue(deferred().promise);
    const { result } = renderHook(() => useAnalysis("d1"));

    act(() => result.current.run(word()));
    act(() => result.current.run(word()));

    expect(api.analyzeWord).toHaveBeenCalledTimes(1);
  });

  it("다른 선택을 요청하면 이전 요청을 취소하고, 늦게 도착한 이전 응답은 새 결과를 덮어쓰지 않는다", async () => {
    const first = deferred<unknown>();
    const second = deferred<unknown>();
    api.analyzeWord.mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
    const { result } = renderHook(() => useAnalysis("d1"));

    act(() => result.current.run(word()));
    const firstSignal = api.analyzeWord.mock.calls[0][1].signal as AbortSignal;
    act(() => result.current.run(word({ text: "bank", startOffset: 10, endOffset: 14 })));

    expect(firstSignal.aborted).toBe(true);
    await act(async () => second.resolve({ lemma: "bank" }));
    await act(async () => first.resolve({ lemma: "river" }));

    expect(result.current.state).toMatchObject({ phase: "success", result: { data: { lemma: "bank" } } });
  });

  it("취소된 이전 요청이 뒤늦게 실패해도 새 요청의 로딩 상태를 바꾸지 않는다", async () => {
    const first = deferred<unknown>();
    api.analyzeWord.mockReturnValueOnce(first.promise).mockReturnValueOnce(deferred().promise);
    const { result } = renderHook(() => useAnalysis("d1"));

    act(() => result.current.run(word()));
    act(() => result.current.run(word({ startOffset: 20, endOffset: 25 })));
    await act(async () => first.reject(new DOMException("aborted", "AbortError")));

    expect(result.current.state.phase).toBe("loading");
  });

  it("닫으면 진행 중인 요청을 취소하고 idle로 돌아가며 그 응답은 버린다", async () => {
    const pending = deferred<unknown>();
    api.analyzeWord.mockReturnValue(pending.promise);
    const { result } = renderHook(() => useAnalysis("d1"));
    act(() => result.current.run(word()));
    const signal = api.analyzeWord.mock.calls[0][1].signal as AbortSignal;

    act(() => result.current.close());
    await act(async () => pending.resolve({ lemma: "river" }));

    expect(signal.aborted).toBe(true);
    expect(result.current.state.phase).toBe("idle");
  });

  it("실패하면 error 상태가 되고, retry는 같은 선택으로 다시 요청한다", async () => {
    api.analyzeWord.mockRejectedValueOnce(new AiBusyError({}, true)).mockResolvedValueOnce({ lemma: "river" });
    const { result } = renderHook(() => useAnalysis("d1"));

    await act(async () => result.current.run(word()));
    expect(result.current.state).toMatchObject({ phase: "error", error: expect.any(AiBusyError) });

    await act(async () => result.current.retry());

    expect(api.analyzeWord).toHaveBeenCalledTimes(2);
    expect(api.analyzeWord.mock.calls[1][0]).toEqual(api.analyzeWord.mock.calls[0][0]);
    expect(result.current.state.phase).toBe("success");
  });

  it("실패한 뒤에는 같은 선택을 다시 눌러도 요청한다(진행 중이 아니므로)", async () => {
    api.analyzeWord.mockRejectedValueOnce(new Error("x")).mockResolvedValueOnce({ lemma: "river" });
    const { result } = renderHook(() => useAnalysis("d1"));

    await act(async () => result.current.run(word()));
    await act(async () => result.current.run(word()));

    expect(api.analyzeWord).toHaveBeenCalledTimes(2);
  });

  it("화면을 떠나면(unmount) 진행 중인 요청을 취소한다", () => {
    api.analyzeWord.mockReturnValue(deferred().promise);
    const { result, unmount } = renderHook(() => useAnalysis("d1"));
    act(() => result.current.run(word()));
    const signal = api.analyzeWord.mock.calls[0][1].signal as AbortSignal;

    unmount();

    expect(signal.aborted).toBe(true);
  });
});
