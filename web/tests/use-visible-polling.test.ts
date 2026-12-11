import { renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useVisiblePolling } from "@/hooks/use-visible-polling";

function setVisibility(state: "visible" | "hidden") {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  document.dispatchEvent(new Event("visibilitychange"));
}

describe("useVisiblePolling", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    setVisibility("visible");
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("active인 동안 주기마다 부르고, active가 아니면 부르지 않는다", () => {
    const callback = vi.fn();
    const { rerender } = renderHook(({ active }) => useVisiblePolling(active, callback, 1000), {
      initialProps: { active: true },
    });

    vi.advanceTimersByTime(3000);
    expect(callback).toHaveBeenCalledTimes(3);

    rerender({ active: false });
    vi.advanceTimersByTime(3000);
    expect(callback).toHaveBeenCalledTimes(3);
  });

  it("탭이 숨겨지면 멈추고, 다시 보이면 즉시 한 번 부른 뒤 이어 간다", () => {
    const callback = vi.fn();
    renderHook(() => useVisiblePolling(true, callback, 1000));

    setVisibility("hidden");
    vi.advanceTimersByTime(5000);
    expect(callback).not.toHaveBeenCalled();

    setVisibility("visible");
    expect(callback).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(1000);
    expect(callback).toHaveBeenCalledTimes(2);
  });

  it("처음부터 탭이 숨겨져 있으면 시작하지 않는다", () => {
    setVisibility("hidden");
    const callback = vi.fn();
    renderHook(() => useVisiblePolling(true, callback, 1000));

    vi.advanceTimersByTime(5000);
    expect(callback).not.toHaveBeenCalled();
  });
});
