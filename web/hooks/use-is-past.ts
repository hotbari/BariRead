"use client";

import { useEffect, useState } from "react";

/** setTimeout이 받을 수 있는 최대 지연(약 24.8일) */
const MAX_DELAY_MS = 2 ** 31 - 1;

/** ISO 8601 시각이 지났는지. 지나는 순간 다시 렌더링한다. 시각이 없거나 읽을 수 없으면 이미 지난 것으로 본다. */
export function useIsPast(iso: string | null | undefined): boolean {
  const target = iso ? Date.parse(iso) : NaN;
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (Number.isNaN(target)) return;
    const remaining = target - Date.now();
    if (remaining <= 0) return;
    const timer = setTimeout(() => setNow(Date.now()), Math.min(remaining, MAX_DELAY_MS));
    return () => clearTimeout(timer);
  }, [target, now]);
  return Number.isNaN(target) || now >= target;
}
