"use client";

import { Loader, X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, type RefObject } from "react";

import { SentenceAnalysisView, TranslationView, WordAnalysisView } from "@/components/reader/analysis-results";
import { SaveWordSection } from "@/components/reader/save-word";
import { Button } from "@/components/ui/button";
import { useAiUsage } from "@/hooks/use-ai-usage";
import { toSelectionRequest, type AnalysisController, type AnalysisKind } from "@/hooks/use-analysis";
import { useIsPast } from "@/hooks/use-is-past";
import { describeAiError } from "@/lib/api/ai";
import { formatResetTime } from "@/lib/format-time";
import { cn } from "@/lib/utils";

const TITLES: Record<AnalysisKind, string> = { word: "단어 분석", sentence: "문장 분석", translation: "번역" };
const LOADING: Record<AnalysisKind, string> = {
  word: "단어를 분석하는 중입니다…",
  sentence: "문장을 분석하는 중입니다…",
  translation: "번역하는 중입니다…",
};

/** Tailwind `lg`(1024px)부터 우측 패널, 그 아래는 하단 시트 */
const DESKTOP_QUERY = "(min-width: 1024px)";

/**
 * 시트가 열리며 선택한 글을 가리면 선택이 시트 위에 보이도록 스크롤하고, 닫을 때 원래 스크롤 위치로 되돌린다
 * (그 사이 사용자가 직접 스크롤했으면 건드리지 않는다).
 */
function useSheetAvoidance(open: boolean, sheetRef: RefObject<HTMLElement | null>, trigger: unknown) {
  const movedRef = useRef<{ original: number; moved: number } | null>(null);
  useLayoutEffect(() => {
    const moved = movedRef.current;
    if (!open) {
      if (moved && Math.abs(window.scrollY - moved.moved) < 4) window.scrollTo(0, moved.original);
      movedRef.current = null;
      return;
    }
    const sheet = sheetRef.current;
    const selection = window.getSelection();
    if (!sheet || window.matchMedia?.(DESKTOP_QUERY).matches || !selection || selection.rangeCount === 0 || selection.isCollapsed) return;
    const rect = selection.getRangeAt(0).getBoundingClientRect?.();
    if (!rect) return;
    const overlap = rect.bottom - (sheet.getBoundingClientRect().top - 12);
    // 선택이 시트에 가리는 만큼 올리되 선택의 윗부분이 화면 밖으로 나가지 않게 한다.
    const delta = Math.min(overlap, Math.max(rect.top - 8, 0));
    if (delta <= 0) return;
    const original = moved?.original ?? window.scrollY;
    window.scrollBy(0, delta);
    movedRef.current = { original, moved: window.scrollY };
  }, [open, sheetRef, trigger]);
}

export function ErrorView({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const view = describeAiError(error);
  const resetPassed = useIsPast(view.resetsAt);
  const retryDisabled = view.limitReached && (!view.resetsAt || !resetPassed);
  return (
    <div role="alert" className="flex flex-col items-start gap-2 text-sm">
      <p className="[overflow-wrap:anywhere]">{view.message}</p>
      {view.limitReached && view.resetsAt && (
        <p className="text-muted-foreground">한도는 {formatResetTime(view.resetsAt)}에 초기화됩니다.</p>
      )}
      {!view.limitReached && view.retryAfter !== undefined && (
        <p className="text-muted-foreground">{Math.ceil(view.retryAfter)}초쯤 뒤에 다시 시도해 주세요.</p>
      )}
      {(view.retryable || view.limitReached) && (
        <Button type="button" variant="outline" className="h-11 px-4" disabled={retryDisabled} onClick={onRetry}>
          다시 시도
        </Button>
      )}
    </div>
  );
}

/**
 * 선택 영역 분석 패널. PC(lg 이상)에서는 원문 오른쪽 열에 고정되고, 모바일에서는 하단 탭 위의 시트(화면 높이의 45%까지)로 뜬다.
 * 닫으면(X, Esc) 진행 중인 요청을 취소하고 독서 화면만 남는다. 브라우저의 선택 표시는 그대로 둔다.
 */
export function AnalysisPanel({ controller, documentId }: { controller: AnalysisController; documentId: string }) {
  const { state, retry, close } = controller;
  const open = state.phase !== "idle";
  const sheetRef = useRef<HTMLElement>(null);
  const usage = useAiUsage(state.phase === "success" || state.phase === "error" ? state : null);
  useSheetAvoidance(open, sheetRef, state.phase);

  useEffect(() => {
    if (!open) return;
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [open, close]);

  const kind = state.phase === "idle" ? null : state.target.kind;
  return (
    <aside
      ref={sheetRef}
      aria-label="번역 및 AI 분석"
      className={cn(
        "flex flex-col gap-3 border bg-background p-4",
        "fixed inset-x-0 bottom-[calc(3.5rem+env(safe-area-inset-bottom))] z-20 max-h-[45dvh] overflow-y-auto overscroll-contain rounded-t-xl border-b-0 shadow-lg",
        "lg:sticky lg:inset-x-auto lg:top-10 lg:bottom-auto lg:z-auto lg:max-h-[calc(100dvh-5rem)] lg:self-start lg:rounded-xl lg:border-b lg:shadow-none",
        !open && "max-lg:hidden",
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <h2 className="min-h-11 content-center text-base font-semibold">{kind ? TITLES[kind] : "번역 및 AI 분석"}</h2>
        {open && (
          <Button type="button" variant="ghost" aria-label="분석 패널 닫기" className="size-11 shrink-0" onClick={close}>
            <X aria-hidden className="size-5" />
          </Button>
        )}
      </div>
      {state.phase !== "idle" && (
        <p className="line-clamp-2 border-l-2 pl-3 text-sm text-muted-foreground [overflow-wrap:anywhere]">
          {state.target.selection.text}
        </p>
      )}
      <div aria-live="polite" aria-busy={state.phase === "loading"} className="flex flex-col gap-3">
        {state.phase === "idle" && (
          <p className="text-sm text-muted-foreground">
            원문에서 단어나 문장을 드래그하면 분석·번역 버튼이 나타납니다. 버튼을 누를 때만 AI가 호출됩니다.
          </p>
        )}
        {state.phase === "loading" && (
          <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader aria-hidden className="size-4 animate-spin" />
            {LOADING[state.target.kind]}
          </p>
        )}
        {state.phase === "error" && <ErrorView error={state.error} onRetry={retry} />}
        {state.phase === "success" && state.result.kind === "word" && (
          <>
            <WordAnalysisView data={state.result.data} />
            <SaveWordSection selection={toSelectionRequest(documentId, state.target.selection)} analysis={state.result.data} />
          </>
        )}
        {state.phase === "success" && state.result.kind === "sentence" && <SentenceAnalysisView data={state.result.data} />}
        {state.phase === "success" && state.result.kind === "translation" && <TranslationView data={state.result.data} />}
      </div>
      {usage && (
        <p className="text-xs text-muted-foreground">
          오늘 남은 AI 호출 {usage.remaining}/{usage.request_limit}회 (캐시된 결과는 세지 않습니다)
        </p>
      )}
    </aside>
  );
}
