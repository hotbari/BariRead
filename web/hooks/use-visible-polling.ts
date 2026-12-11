"use client";

import { useEffect, useRef } from "react";

/**
 * `active`인 동안 `intervalMs`마다 `callback`을 부른다. 탭이 숨겨지면 멈추고,
 * 다시 보이면 곧바로 한 번 부른 뒤 주기를 이어 간다.
 */
export function useVisiblePolling(active: boolean, callback: () => void, intervalMs = 5000) {
  const callbackRef = useRef(callback);
  useEffect(() => {
    callbackRef.current = callback;
  });

  useEffect(() => {
    if (!active) return;
    let timer: ReturnType<typeof setInterval> | undefined;
    const start = () => {
      timer ??= setInterval(() => callbackRef.current(), intervalMs);
    };
    const stop = () => {
      clearInterval(timer);
      timer = undefined;
    };
    const handleVisibility = () => {
      if (document.visibilityState === "visible") {
        callbackRef.current();
        start();
      } else {
        stop();
      }
    };

    if (document.visibilityState === "visible") start();
    document.addEventListener("visibilitychange", handleVisibility);
    return () => {
      stop();
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [active, intervalMs]);
}
