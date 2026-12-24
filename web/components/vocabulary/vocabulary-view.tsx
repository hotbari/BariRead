"use client";

import { BookMarked, Search } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { Mascot } from "@/components/mascot";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { describeVocabularyError, listVocabulary, type VocabularyRead, type VocabularyStatus } from "@/lib/api/vocabulary";
import { formatDate } from "@/lib/document-display";
import { cn } from "@/lib/utils";
import { VOCABULARY_STATUS_LABELS } from "@/lib/vocabulary-display";

const PAGE_SIZE = 20;
const FILTERS: { value: VocabularyStatus | null; label: string }[] = [
  { value: null, label: "전체" },
  ...(Object.entries(VOCABULARY_STATUS_LABELS) as [VocabularyStatus, string][]).map(([value, label]) => ({ value, label })),
];

type Load =
  | { phase: "loading" }
  | { phase: "error"; message: string }
  | { phase: "ready"; items: VocabularyRead[]; total: number; loadingMore: boolean; moreFailed: boolean };

function WordItem({ word }: { word: VocabularyRead }) {
  return (
    <li>
      <Link
        href={`/vocabulary/${word.id}`}
        className="flex min-h-11 flex-col gap-1 rounded-xl border bg-card p-4 text-card-foreground outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50"
      >
        <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="text-base font-semibold [overflow-wrap:anywhere]">{word.term}</span>
          {word.part_of_speech && <Badge variant="outline">{word.part_of_speech}</Badge>}
          <Badge variant="secondary">{VOCABULARY_STATUS_LABELS[word.status]}</Badge>
        </span>
        {word.dictionary_definition && (
          <span className="line-clamp-1 text-sm text-muted-foreground [overflow-wrap:anywhere]">{word.dictionary_definition}</span>
        )}
        <span className="text-xs text-muted-foreground">다음 복습 {formatDate(word.next_review_at)}</span>
      </Link>
    </li>
  );
}

export function VocabularyView() {
  const [status, setStatus] = useState<VocabularyStatus | null>(null);
  const [draft, setDraft] = useState("");
  const [query, setQuery] = useState("");
  const [load, setLoad] = useState<Load>({ phase: "loading" });
  const [attempt, setAttempt] = useState(0);
  const requestRef = useRef<AbortController | null>(null);

  // 필터·검색어가 바뀌거나 다시 시도하면 첫 쪽부터 다시 읽고, 이전 요청은 취소한다.
  useEffect(() => {
    const controller = new AbortController();
    requestRef.current = controller;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 조건이 바뀌면 목록을 처음부터 다시 읽는다
    setLoad({ phase: "loading" });
    listVocabulary({ status: status ?? undefined, q: query || undefined, limit: PAGE_SIZE }, { signal: controller.signal }).then(
      (page) => {
        if (!controller.signal.aborted) setLoad({ phase: "ready", items: page.items, total: page.total, loadingMore: false, moreFailed: false });
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setLoad({ phase: "error", message: describeVocabularyError(error) });
      },
    );
    return () => controller.abort();
  }, [status, query, attempt]);

  const loadMore = useCallback(() => {
    if (load.phase !== "ready" || load.loadingMore) return;
    const controller = requestRef.current;
    if (!controller) return;
    setLoad({ ...load, loadingMore: true, moreFailed: false });
    listVocabulary({ status: status ?? undefined, q: query || undefined, limit: PAGE_SIZE, offset: load.items.length }, { signal: controller.signal }).then(
      (page) => {
        if (!controller.signal.aborted) setLoad({ phase: "ready", items: [...load.items, ...page.items], total: page.total, loadingMore: false, moreFailed: false });
      },
      () => {
        if (!controller.signal.aborted) setLoad({ ...load, loadingMore: false, moreFailed: true });
      },
    );
  }, [load, status, query]);

  function handleSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setQuery(draft.trim());
  }

  const filtered = status !== null || query !== "";
  return (
    <div className="mt-6 flex flex-col gap-5">
      <form role="search" aria-label="단어 검색" onSubmit={handleSearch} className="flex gap-2">
        <Input
          type="search"
          aria-label="단어 검색어"
          placeholder="단어나 기본형 검색"
          maxLength={100}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          className="h-11"
        />
        <Button type="submit" variant="outline" className="h-11 shrink-0 gap-1.5 px-4">
          <Search aria-hidden />
          검색
        </Button>
      </form>
      <div role="group" aria-label="학습 상태" className="flex flex-wrap gap-2">
        {FILTERS.map(({ value, label }) => (
          <Button
            key={label}
            type="button"
            variant={status === value ? "default" : "outline"}
            aria-pressed={status === value}
            className={cn("h-11 px-4")}
            onClick={() => setStatus(value)}
          >
            {label}
          </Button>
        ))}
      </div>

      {load.phase === "loading" && (
        <p role="status" className="text-sm text-muted-foreground">
          단어를 불러오는 중입니다…
        </p>
      )}
      {load.phase === "error" && (
        <div role="alert" className="flex flex-col items-start gap-3">
          <p className="text-sm text-destructive">{load.message}</p>
          <Button type="button" variant="outline" className="h-11 px-4" onClick={() => setAttempt((n) => n + 1)}>
            다시 시도
          </Button>
        </div>
      )}
      {load.phase === "ready" && load.items.length === 0 && (
        <div className="flex flex-col items-center gap-3 rounded-xl border border-dashed px-6 py-12 text-center">
          {filtered ? <BookMarked aria-hidden className="size-8 text-muted-foreground" /> : <Mascot variant="sprout" />}
          <h2 className="text-base font-semibold">{filtered ? "조건에 맞는 단어가 없습니다" : "저장한 단어가 없습니다"}</h2>
          <p className="text-sm text-muted-foreground">
            {filtered
              ? "검색어나 학습 상태 필터를 바꿔 보세요."
              : "문서를 읽다가 단어를 선택하고 분석 결과에서 ‘단어장에 저장’을 누르면 이곳에 모입니다."}
          </p>
          {!filtered && (
            <Link href="/documents" className="inline-flex min-h-11 items-center text-sm font-medium underline underline-offset-4">
              문서 목록으로
            </Link>
          )}
        </div>
      )}
      {load.phase === "ready" && load.items.length > 0 && (
        <section aria-label="저장한 단어" className="flex flex-col gap-3">
          <p className="text-sm text-muted-foreground">
            {filtered ? `조건에 맞는 단어 ${load.total}개` : `저장한 단어 ${load.total}개`}
          </p>
          <ul className="flex flex-col gap-3">
            {load.items.map((word) => (
              <WordItem key={word.id} word={word} />
            ))}
          </ul>
          {load.moreFailed && (
            <p role="alert" className="text-sm text-destructive">
              다음 단어를 불러오지 못했습니다.
            </p>
          )}
          {load.items.length < load.total && (
            <Button type="button" variant="outline" className="h-11 px-4" disabled={load.loadingMore} onClick={loadMore}>
              {load.loadingMore ? "불러오는 중…" : "더 보기"}
            </Button>
          )}
        </section>
      )}
    </div>
  );
}
