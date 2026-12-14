"use client";

import { useCallback, useEffect, useState } from "react";

import { getStatsSummary, type StatsSummary } from "@/lib/api/stats";

export type StatsLoad = { phase: "loading" } | { phase: "error" } | { phase: "ready"; stats: StatsSummary };

/** 학습 통계 요약을 마운트 때 한 번 읽는다. 실패하면 `retry`로 다시 읽는다. 언마운트하면 요청을 취소한다. */
export function useStatsSummary(): { load: StatsLoad; retry: () => void } {
  const [load, setLoad] = useState<StatsLoad>({ phase: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 마운트·다시 시도 때 학습 통계를 읽는다
    setLoad({ phase: "loading" });
    getStatsSummary({ signal: controller.signal }).then(
      (stats) => {
        if (!controller.signal.aborted) setLoad({ phase: "ready", stats });
      },
      () => {
        if (!controller.signal.aborted) setLoad({ phase: "error" });
      },
    );
    return () => controller.abort();
  }, [attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  return { load, retry };
}
