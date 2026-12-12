"use client";

import { useEffect, useState } from "react";

import { getAiUsage, type AiUsage } from "@/lib/api/ai";

/** 오늘의 AI 사용량. `refreshKey`가 바뀔 때(분석이 끝날 때)마다 다시 읽는다. 읽지 못하면 조용히 null로 둔다. */
export function useAiUsage(refreshKey: unknown): AiUsage | null {
  const [usage, setUsage] = useState<AiUsage | null>(null);
  useEffect(() => {
    let cancelled = false;
    getAiUsage().then(
      (next) => !cancelled && setUsage(next),
      () => {},
    );
    return () => {
      cancelled = true;
    };
  }, [refreshKey]);
  return usage;
}
