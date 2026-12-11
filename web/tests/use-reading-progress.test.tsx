import { act, renderHook } from "@testing-library/react";
import { StrictMode, type ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  createReadingSession: vi.fn(),
  getReadingPosition: vi.fn(),
  updateReadingSession: vi.fn(),
}));
vi.mock("@/lib/api/reading", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/reading")>()),
  ...api,
}));

import { useReadingProgress } from "@/hooks/use-reading-progress";

const web = (segment_index: number, offset_ratio = 0) => ({ type: "web", segment_index, offset_ratio }) as const;

beforeEach(() => {
  Object.values(api).forEach((fn) => fn.mockReset());
  api.createReadingSession.mockResolvedValue({ id: "s1" });
  api.getReadingPosition.mockResolvedValue(null);
  api.updateReadingSession.mockResolvedValue({ id: "s1" });
});
afterEach(() => {
  vi.useRealTimers();
});

async function setup(wrapper?: ({ children }: { children: ReactNode }) => ReactNode) {
  vi.useFakeTimers();
  const hook = renderHook(() => useReadingProgress("d1"), { wrapper });
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
  return hook;
}

describe("useReadingProgress", () => {
  it("열 때 세션을 한 번 만들고 저장된 위치를 initial로 돌려준다", async () => {
    api.getReadingPosition.mockResolvedValue(web(7, 0.4));

    const { result } = await setup();

    expect(api.createReadingSession).toHaveBeenCalledTimes(1);
    expect(api.createReadingSession).toHaveBeenCalledWith("d1");
    expect(result.current.loaded).toBe(true);
    expect(result.current.initial).toEqual(web(7, 0.4));
  });

  it("위치를 읽지 못해도 loaded가 되어 처음부터 읽을 수 있다", async () => {
    api.getReadingPosition.mockRejectedValue(new Error("x"));

    const { result } = await setup();

    expect(result.current.loaded).toBe(true);
    expect(result.current.initial).toBeNull();
  });

  it("Strict Mode에서도 세션 POST는 한 번이다", async () => {
    await setup(({ children }) => <StrictMode>{children}</StrictMode>);

    expect(api.createReadingSession).toHaveBeenCalledTimes(1);
  });

  it("연속된 위치 변경은 디바운스해서 마지막 위치만 세션에 PATCH한다", async () => {
    const { result } = await setup();

    act(() => {
      result.current.save(web(1));
      result.current.save(web(2));
      result.current.save(web(3, 0.5));
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(api.updateReadingSession).not.toHaveBeenCalled();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });

    expect(api.updateReadingSession).toHaveBeenCalledTimes(1);
    expect(api.updateReadingSession).toHaveBeenCalledWith("s1", web(3, 0.5));
    expect(api.createReadingSession).toHaveBeenCalledTimes(1);
  });

  it("직전에 저장한 위치와 같으면 다시 보내지 않는다", async () => {
    const { result } = await setup();

    for (const position of [web(2), web(2)]) {
      act(() => result.current.save(position));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(2000);
      });
    }

    expect(api.updateReadingSession).toHaveBeenCalledTimes(1);
  });

  it("복원한 위치와 같은 위치는 다시 저장하지 않는다", async () => {
    api.getReadingPosition.mockResolvedValue({ type: "pdf", page: 4 });
    const { result } = await setup();

    act(() => result.current.save({ type: "pdf", page: 4 }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });

    expect(api.updateReadingSession).not.toHaveBeenCalled();
  });

  it("탭이 숨겨지면 기다리지 않고 바로 저장한다", async () => {
    const { result } = await setup();

    act(() => result.current.save(web(5)));
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "hidden" });
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
      await vi.advanceTimersByTimeAsync(0);
    });
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });

    expect(api.updateReadingSession).toHaveBeenCalledWith("s1", web(5));
  });

  it("화면을 떠날 때 대기 중인 위치를 저장한다", async () => {
    const { result, unmount } = await setup();

    act(() => result.current.save(web(9)));
    unmount();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });

    expect(api.updateReadingSession).toHaveBeenCalledWith("s1", web(9));
  });

  it("세션 생성이 실패하면 저장을 건너뛰고, PATCH가 실패하면 다음 변경 때 다시 시도한다", async () => {
    api.createReadingSession.mockRejectedValue(new Error("x"));
    const failed = await setup();
    act(() => failed.result.current.save(web(1)));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(api.updateReadingSession).not.toHaveBeenCalled();
    failed.unmount();

    api.createReadingSession.mockResolvedValue({ id: "s2" });
    api.updateReadingSession.mockRejectedValueOnce(new Error("x"));
    const { result } = await setup();
    for (let i = 0; i < 2; i++) {
      act(() => result.current.save(web(4)));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(2000);
      });
    }
    expect(api.updateReadingSession).toHaveBeenCalledTimes(2);
  });
});
