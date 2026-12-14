"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { getTodayReviews } from "@/lib/api/reviews";

type Load =
  | { phase: "loading" }
  | { phase: "error" }
  | { phase: "ready"; available: number; doneToday: number; dailyLimit: number; limitReached: boolean };

/** 홈의 "오늘의 복습" 카드. 복습 수를 읽지 못해도 이 카드만 오류를 보이고 홈의 나머지는 그대로다. */
export function TodayReviewCard() {
  const [load, setLoad] = useState<Load>({ phase: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 마운트·다시 시도 때 오늘의 복습 수를 읽는다
    setLoad({ phase: "loading" });
    getTodayReviews().then(
      (queue) => {
        if (active) setLoad({ phase: "ready", available: queue.items.length, doneToday: queue.done_today, dailyLimit: queue.daily_limit, limitReached: queue.limit_reached });
      },
      () => {
        if (active) setLoad({ phase: "error" });
      },
    );
    return () => {
      active = false;
    };
  }, [attempt]);

  return (
    <section aria-labelledby="today-review-heading" className="rounded-xl border bg-card p-5 text-card-foreground">
      <h2 id="today-review-heading" className="text-base font-semibold">
        오늘의 복습
      </h2>
      {load.phase === "loading" && (
        <p role="status" className="mt-2 text-sm text-muted-foreground">
          복습할 단어를 확인하는 중입니다…
        </p>
      )}
      {load.phase === "error" && (
        <div role="alert" className="mt-2 flex flex-col items-start gap-3">
          <p className="text-sm text-destructive">복습할 단어 수를 불러오지 못했습니다.</p>
          <Button type="button" variant="outline" className="h-11 px-4" onClick={() => setAttempt((n) => n + 1)}>
            다시 시도
          </Button>
        </div>
      )}
      {load.phase === "ready" && load.limitReached && (
        <div className="mt-2 flex flex-col gap-1">
          <p className="text-sm font-medium">오늘 목표를 마쳤습니다</p>
          <p className="text-sm text-muted-foreground">
            오늘 {load.doneToday} / {load.dailyLimit}
          </p>
        </div>
      )}
      {load.phase === "ready" && !load.limitReached && load.available === 0 && <p className="mt-2 text-sm text-muted-foreground">오늘 복습할 단어가 없습니다.</p>}
      {load.phase === "ready" && !load.limitReached && load.available > 0 && (
        <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm">
            오늘 복습할 단어 <strong className="text-lg font-semibold">{load.available}개</strong>
          </p>
          <Link href="/review" className="inline-flex min-h-11 items-center rounded-lg bg-primary px-4 text-sm font-medium text-primary-foreground hover:bg-primary/80">
            복습 시작
          </Link>
        </div>
      )}
    </section>
  );
}
