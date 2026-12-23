"use client";

import { useSyncExternalStore } from "react";

/** Tailwind `lg`(1024px). 분석 패널이 우측 열이 되는 폭과 같다. */
const DESKTOP_QUERY = "(min-width: 1024px)";

function subscribe(onChange: () => void) {
  const query = window.matchMedia?.(DESKTOP_QUERY);
  query?.addEventListener?.("change", onChange);
  return () => query?.removeEventListener?.("change", onChange);
}

/** 우측 패널이 열로 놓이는 폭인지. matchMedia가 없으면(서버 렌더링·jsdom) false다. */
export function useIsDesktop(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => window.matchMedia?.(DESKTOP_QUERY).matches ?? false,
    () => false,
  );
}
