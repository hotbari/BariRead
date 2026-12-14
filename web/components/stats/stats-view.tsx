"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { useStatsSummary } from "@/hooks/use-stats-summary";
import type { StatsSummary } from "@/lib/api/stats";
import type { VocabularyStatus } from "@/lib/api/vocabulary";
import { VOCABULARY_STATUS_LABELS } from "@/lib/vocabulary-display";

/** 길고 붙은 영어 단어가 카드 폭을 밀어내지 않게 한다 */
const WRAP = "[overflow-wrap:anywhere]";

const STATUS_ORDER: VocabularyStatus[] = ["NEW", "LEARNING", "MASTERED"];

function Card({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={id} className="rounded-xl border bg-card p-5 text-card-foreground">
      <h2 id={id} className="text-base font-semibold">
        {title}
      </h2>
      {children}
    </section>
  );
}

/** 숫자 하나와 이름. 좁은 화면에서는 한 줄에 하나씩 카드처럼 쌓인다. */
function Figure({ label, value, unit, children }: { label: string; value: number | string; unit?: string; children?: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1 rounded-lg border px-4 py-3">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="text-2xl font-semibold">
        {value}
        {unit && <span className="ml-0.5 text-base font-medium">{unit}</span>}
      </dd>
      {children}
    </div>
  );
}

function VocabularyCard({ stats }: { stats: StatsSummary["vocabulary"] }) {
  return (
    <Card id="stats-vocabulary" title="저장한 단어">
      <p className="mt-2 text-sm">
        지금까지 저장한 단어 <strong className="text-lg font-semibold">{stats.total}개</strong>
      </p>
      <dl className="mt-3 grid gap-3 sm:grid-cols-3">
        {STATUS_ORDER.map((status) => {
          const count = stats.by_status[status];
          const percent = stats.total > 0 ? Math.round((count / stats.total) * 100) : 0;
          return (
            <Figure key={status} label={VOCABULARY_STATUS_LABELS[status]} value={count} unit="개">
              {/* 막대는 보조 표시다. 같은 값을 글자(개수·비율)로도 보여 주어 색에만 기대지 않는다. */}
              <div aria-hidden className="h-2 overflow-hidden rounded-full bg-muted">
                <div className="h-full rounded-full bg-primary" style={{ width: `${percent}%` }} />
              </div>
              <span className="text-xs text-muted-foreground">전체의 {percent}%</span>
            </Figure>
          );
        })}
      </dl>
    </Card>
  );
}

function WeeklyReviewCard({ stats }: { stats: StatsSummary["reviews_this_week"] }) {
  const rate = stats.success_rate === null ? null : Math.round(stats.success_rate * 100);
  return (
    <Card id="stats-reviews" title="이번 주 복습">
      <dl className="mt-3 grid gap-3 sm:grid-cols-2">
        <Figure label="복습한 횟수" value={stats.review_count} unit="회" />
        {rate === null ? (
          <div className="flex min-w-0 flex-col gap-1 rounded-lg border px-4 py-3">
            <dt className="text-sm text-muted-foreground">성공률</dt>
            <dd className="text-sm">아직 복습 기록이 없습니다</dd>
          </div>
        ) : (
          <Figure label="성공률" value={rate} unit="%">
            <span className="text-xs text-muted-foreground">
              {stats.review_count}회 중 {stats.success_count}회 성공
            </span>
          </Figure>
        )}
      </dl>
      <p className="mt-3 text-xs text-muted-foreground">
        성공은 복습에서 &lsquo;보통&rsquo;이나 &lsquo;쉬움&rsquo;을 고른 경우입니다. 이번 주는 UTC 월요일 00:00에 시작해 다음 월요일 00:00 전에 끝납니다.
      </p>
    </Card>
  );
}

function ReadingCard({ stats }: { stats: StatsSummary["reading"] }) {
  return (
    <Card id="stats-reading" title="독서 활동">
      <dl className="mt-3 grid gap-3 sm:grid-cols-2">
        <Figure label="읽은 문서" value={stats.documents_read} unit="개" />
        <Figure label="독서 세션" value={stats.session_count} unit="회" />
      </dl>
    </Card>
  );
}

function MissedWordsCard({ words }: { words: StatsSummary["frequently_missed"] }) {
  return (
    <Card id="stats-missed" title="자주 틀리는 단어">
      {words.length === 0 ? (
        <p className="mt-2 text-sm text-muted-foreground">복습에서 &lsquo;다시&rsquo;를 고른 단어가 아직 없습니다.</p>
      ) : (
        <>
          <p className="mt-1 text-xs text-muted-foreground">복습에서 &lsquo;다시&rsquo;를 고른 횟수가 많은 순입니다.</p>
          <ol className="mt-3 flex flex-col gap-2">
            {words.map((word) => (
              <li key={word.vocabulary_id}>
                <Link
                  href={`/vocabulary/${word.vocabulary_id}`}
                  className="flex min-h-11 flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded-lg border px-4 py-2 text-sm hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50 outline-none"
                >
                  <span lang="en" className={`min-w-0 font-medium ${WRAP}`}>
                    {word.term}
                  </span>
                  <span className="text-muted-foreground">다시 {word.again_count}회</span>
                </Link>
              </li>
            ))}
          </ol>
        </>
      )}
    </Card>
  );
}

export function StatsView() {
  const { load, retry } = useStatsSummary();

  if (load.phase === "loading") {
    return (
      <p role="status" className="mt-4 text-sm text-muted-foreground">
        학습 통계를 불러오는 중입니다…
      </p>
    );
  }
  if (load.phase === "error") {
    return (
      <div role="alert" className="mt-4 flex flex-col items-start gap-3">
        <p className="text-sm text-destructive">학습 통계를 불러오지 못했습니다.</p>
        <Button type="button" variant="outline" className="h-11 px-4" onClick={retry}>
          다시 시도
        </Button>
      </div>
    );
  }

  const { stats } = load;
  const hasNoRecords = stats.vocabulary.total === 0 && stats.reviews_this_week.review_count === 0;
  return (
    <div className="mt-6 flex flex-col gap-4">
      {hasNoRecords && (
        <section aria-label="기록 없음" className="rounded-xl border border-dashed p-5 text-sm">
          <p>아직 쌓인 학습 기록이 없습니다.</p>
          <p className="mt-1 text-muted-foreground">책을 읽다가 단어를 저장하고 복습하면 이곳에 숫자로 쌓입니다.</p>
          <Link href="/documents" className="mt-3 inline-flex min-h-11 items-center rounded-lg bg-primary px-4 font-medium text-primary-foreground hover:bg-primary/80">
            문서 열기
          </Link>
        </section>
      )}
      <VocabularyCard stats={stats.vocabulary} />
      <WeeklyReviewCard stats={stats.reviews_this_week} />
      <ReadingCard stats={stats.reading} />
      <MissedWordsCard words={stats.frequently_missed} />
    </div>
  );
}
