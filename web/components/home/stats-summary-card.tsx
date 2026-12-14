"use client";

import Link from "next/link";

import { Button } from "@/components/ui/button";
import { useStatsSummary } from "@/hooks/use-stats-summary";

/** 홈의 "학습 통계" 카드. 통계를 읽지 못해도 이 카드만 오류를 보이고 홈의 나머지는 그대로다. */
export function StatsSummaryCard() {
  const { load, retry } = useStatsSummary();

  return (
    <section aria-labelledby="home-stats-heading" className="rounded-xl border bg-card p-5 text-card-foreground">
      <h2 id="home-stats-heading" className="text-base font-semibold">
        학습 통계
      </h2>
      {load.phase === "loading" && (
        <p role="status" className="mt-2 text-sm text-muted-foreground">
          학습 통계를 불러오는 중입니다…
        </p>
      )}
      {load.phase === "error" && (
        <div role="alert" className="mt-2 flex flex-col items-start gap-3">
          <p className="text-sm text-destructive">학습 통계를 불러오지 못했습니다.</p>
          <Button type="button" variant="outline" className="h-11 px-4" onClick={retry}>
            다시 시도
          </Button>
        </div>
      )}
      {load.phase === "ready" && (
        <div className="mt-2 flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm">
            저장한 단어 <strong className="text-lg font-semibold">{load.stats.vocabulary.total}개</strong>
            <span aria-hidden className="mx-2 text-muted-foreground">
              ·
            </span>
            이번 주 복습 <strong className="text-lg font-semibold">{load.stats.reviews_this_week.review_count}회</strong>
          </p>
          <Link href="/stats" className="inline-flex min-h-11 items-center rounded-lg border px-4 text-sm font-medium hover:bg-muted">
            학습 통계 보기
          </Link>
        </div>
      )}
    </section>
  );
}
