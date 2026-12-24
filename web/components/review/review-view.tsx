"use client";

import { CircleCheck, Loader } from "lucide-react";
import Link from "next/link";
import { useEffect } from "react";

import { Mascot } from "@/components/mascot";
import { AiNotice } from "@/components/reader/analysis-results";
import { ContextSection, DetailSection, ExampleSection } from "@/components/vocabulary/word-details";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useDocumentTitles } from "@/hooks/use-document-titles";
import { useReviewSession } from "@/hooks/use-review-session";
import type { ReviewRating } from "@/lib/api/reviews";
import type { VocabularyDetail } from "@/lib/api/vocabulary";

const RATINGS: { rating: ReviewRating; label: string; key: string }[] = [
  { rating: "AGAIN", label: "다시", key: "1" },
  { rating: "HARD", label: "어려움", key: "2" },
  { rating: "GOOD", label: "보통", key: "3" },
  { rating: "EASY", label: "쉬움", key: "4" },
];

function LinkToVocabulary({ children = "단어장으로" }: { children?: string }) {
  return (
    <Link href="/vocabulary" className="inline-flex min-h-11 items-center justify-center rounded-lg border px-4 text-sm font-medium hover:bg-muted">
      {children}
    </Link>
  );
}

function Front({ word }: { word: VocabularyDetail }) {
  const sentence = word.contexts[0]?.original_sentence;
  return (
    <div className="flex flex-col gap-3">
      <p lang="en" className="text-3xl font-semibold [overflow-wrap:anywhere]">
        {word.term}
      </p>
      {word.part_of_speech && (
        <div>
          <Badge variant="outline">{word.part_of_speech}</Badge>
        </div>
      )}
      {sentence && (
        <p lang="en" className="line-clamp-4 border-l-2 pl-3 text-sm text-muted-foreground [overflow-wrap:anywhere]">
          {sentence}
        </p>
      )}
    </div>
  );
}

function Back({ word, documentTitles }: { word: VocabularyDetail; documentTitles: Record<string, string> }) {
  const meaning = word.contexts.find((c) => c.contextual_meaning)?.contextual_meaning;
  return (
    <div className="flex flex-col gap-4 border-t pt-4">
      <AiNotice />
      {meaning && (
        <DetailSection title="문맥상 의미">
          <p>{meaning}</p>
        </DetailSection>
      )}
      <DetailSection title="사전적 의미">
        {word.dictionary_definition ? <p>{word.dictionary_definition}</p> : <p className="text-muted-foreground">저장된 정의가 없습니다.</p>}
      </DetailSection>
      <ExampleSection word={word} />
      <ContextSection contexts={word.contexts} documentTitles={documentTitles} />
    </div>
  );
}

/** 오늘 목표를 채운 화면. 시작할 때 이미 한도에 닿았거나 세션 중 마지막 카드로 닿았을 때 같이 쓴다. */
function GoalReached({ done, goal, remaining }: { done: number; goal: number; remaining: number }) {
  return (
    <div className="mt-6 flex flex-col items-center gap-3 rounded-xl border px-6 py-12 text-center">
      <CircleCheck aria-hidden className="size-8" />
      <h2 className="text-base font-semibold">오늘 목표를 마쳤습니다</h2>
      <p className="text-sm font-medium">
        오늘 {done} / {goal}
      </p>
      <p className="text-sm text-muted-foreground">{remaining > 0 ? `기한이 지난 단어 ${remaining}개가 남아 있습니다.` : "기한이 지난 단어가 더 없습니다."}</p>
      <LinkToVocabulary />
    </div>
  );
}

export function ReviewView() {
  const { state, reveal, rate, reload } = useReviewSession();
  const documentTitles = useDocumentTitles();
  const rateEnabled = state.phase === "ready" && state.revealed && !state.submitting;

  // 답을 연 뒤에는 1~4 키로 평가한다(입력란에 글을 쓰는 중이거나 조합 키를 누른 경우는 제외).
  useEffect(() => {
    if (!rateEnabled) return;
    const handleKey = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target;
      if (target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName))) return;
      const match = RATINGS.find((r) => r.key === event.key);
      if (match) rate(match.rating);
    };
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [rateEnabled, rate]);

  if (state.phase === "loading") {
    return (
      <p role="status" className="mt-6 flex items-center gap-2 text-sm text-muted-foreground">
        <Loader aria-hidden className="size-4 animate-spin" />
        오늘의 복습을 불러오는 중입니다…
      </p>
    );
  }
  if (state.phase === "error") {
    return (
      <div role="alert" className="mt-6 flex flex-col items-start gap-3">
        <p className="text-sm text-destructive">오늘의 복습을 불러오지 못했습니다.</p>
        <Button type="button" variant="outline" className="h-11 px-4" onClick={reload}>
          다시 시도
        </Button>
      </div>
    );
  }

  const { queue, index } = state;
  const total = queue.items.length;
  // 서버가 센 오늘 평가 수에 이 세션에서 저장한 수를 더한다(다음 로드에서 서버 값으로 맞춘다).
  const done = queue.done_today + state.reviewed;
  const remaining = Math.max(queue.total_due - total, 0);
  if (queue.limit_reached) {
    return <GoalReached done={queue.done_today} goal={queue.daily_limit} remaining={queue.total_due} />;
  }
  if (total === 0) {
    return (
      <div className="mt-6 flex flex-col items-center gap-3 rounded-xl border border-dashed px-6 py-12 text-center">
        <Mascot variant="heart" />
        <h2 className="text-base font-semibold">오늘 복습할 단어가 없습니다</h2>
        <p className="text-sm text-muted-foreground">문서를 읽다가 저장한 단어는 다음 복습일이 되면 이곳에 나타납니다.</p>
        <LinkToVocabulary />
      </div>
    );
  }
  if (index >= total) {
    if (done >= queue.daily_limit) return <GoalReached done={done} goal={queue.daily_limit} remaining={remaining} />;
    return (
      <div className="mt-6 flex flex-col items-center gap-3 rounded-xl border px-6 py-12 text-center">
        <CircleCheck aria-hidden className="size-8" />
        <h2 className="text-base font-semibold">오늘의 복습을 마쳤습니다</h2>
        <p className="text-sm text-muted-foreground">단어 {state.reviewed}개의 복습 결과를 저장했습니다.</p>
        {state.notice && <p className="text-sm text-muted-foreground">{state.notice}</p>}
        <LinkToVocabulary />
      </div>
    );
  }

  const word = queue.items[index];
  return (
    <section aria-label="복습 카드" className="mt-6 flex max-w-2xl flex-col gap-4">
      <div className="flex flex-col gap-1.5">
        <p aria-live="polite" className="text-sm font-medium">
          오늘 {done} / {queue.daily_limit}
        </p>
        <div role="progressbar" aria-label="복습 진행" aria-valuemin={0} aria-valuemax={queue.daily_limit} aria-valuenow={done} className="h-1.5 overflow-hidden rounded-full bg-muted">
          <div className="h-full bg-primary" style={{ width: `${Math.min((done / queue.daily_limit) * 100, 100)}%` }} />
        </div>
      </div>
      {state.notice && (
        <p role="status" className="rounded-md bg-muted px-3 py-2 text-sm">
          {state.notice}
        </p>
      )}
      <article aria-label={`복습 카드 ${word.term}`} className="flex flex-col gap-4 rounded-xl border bg-card p-5 text-card-foreground">
        <Front word={word} />
        {!state.revealed && (
          <Button type="button" className="h-12 w-full px-4" onClick={reveal}>
            답 보기
          </Button>
        )}
        {state.revealed && <Back word={word} documentTitles={documentTitles} />}
      </article>
      {state.revealed && (
        <div role="group" aria-label="기억 평가" className="flex flex-col gap-2">
          {state.rateFailed && (
            <p role="alert" className="text-sm text-destructive">
              복습 결과를 저장하지 못했습니다. 다시 선택해 주세요.
            </p>
          )}
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {RATINGS.map(({ rating, label, key }) => (
              <Button
                key={rating}
                type="button"
                variant="outline"
                className="h-12 flex-col gap-0 px-2"
                disabled={state.submitting}
                aria-keyshortcuts={key}
                onClick={() => rate(rating)}
              >
                {label}
                <span aria-hidden className="text-xs text-muted-foreground">
                  {key}
                </span>
              </Button>
            ))}
          </div>
          <p className="text-xs text-muted-foreground">키보드 1~4로도 고를 수 있습니다.</p>
        </div>
      )}
    </section>
  );
}
