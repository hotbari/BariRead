"use client";

import { BookMarked, Check, Loader } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { useSaveWord } from "@/hooks/use-save-word";
import type { SelectionRequest, WordAnalysis } from "@/lib/api/ai";
import { describeSaveError, type SaveOutcome } from "@/lib/api/vocabulary";

const OUTCOME_MESSAGES: Record<SaveOutcome, string> = {
  CREATED: "단어장에 저장했습니다.",
  CONTEXT_ADDED: "이미 저장된 단어입니다. 이 문서의 문맥을 추가했습니다.",
  ALREADY_SAVED: "이미 저장된 단어입니다.",
};

/**
 * 단어 분석 결과 아래의 저장 영역. 사용자가 버튼을 누를 때만 저장한다(자동 저장 없음).
 * 저장 취소는 이 문맥 하나가 아니라 단어 전체(모든 문맥·복습 기록)를 지우므로 확인을 거친다.
 */
export function SaveWordSection({ selection, analysis }: { selection: SelectionRequest; analysis: WordAnalysis }) {
  const { state, save, askRemove, cancelRemove, remove } = useSaveWord(selection, analysis);
  const error = state.phase === "error" ? describeSaveError(state.error) : null;

  return (
    <section aria-label="단어장 저장" className="flex flex-col gap-2 border-t pt-4">
      {(state.phase === "idle" || state.phase === "saving" || state.phase === "error") && (
        <Button type="button" className="h-11 w-full gap-2 px-4" disabled={state.phase === "saving"} onClick={save}>
          {state.phase === "saving" ? <Loader aria-hidden className="animate-spin" /> : <BookMarked aria-hidden />}
          {state.phase === "saving" ? "저장하는 중…" : error?.retryable ? "다시 저장" : "단어장에 저장"}
        </Button>
      )}
      {error && (
        <p role="alert" className="text-sm [overflow-wrap:anywhere]">
          {error.message}
        </p>
      )}
      {state.phase === "saved" && (
        <>
          <Button type="button" variant="secondary" className="h-11 w-full gap-2 px-4" disabled>
            <Check aria-hidden />
            저장됨
          </Button>
          <p role="status" className="text-sm [overflow-wrap:anywhere]">
            {OUTCOME_MESSAGES[state.outcome]}
          </p>
          <Link href={`/vocabulary/${state.vocabularyId}`} className="inline-flex min-h-11 w-fit items-center text-sm font-medium underline underline-offset-4">
            단어장에서 보기
          </Link>
          {!state.confirming && (
            <Button type="button" variant="ghost" className="h-11 px-4" onClick={askRemove}>
              저장 취소
            </Button>
          )}
          {state.confirming && (
            <div role="group" aria-label="저장 취소 확인" className="flex flex-col gap-2 rounded-md border border-destructive/40 p-3 text-sm">
              <p className="[overflow-wrap:anywhere]">
                저장을 취소하면 단어 &lsquo;{analysis.lemma}&rsquo;와 저장된 모든 문맥·복습 기록이 단어장에서 삭제됩니다.
                이 문서의 문맥만 지우는 것이 아닙니다.
              </p>
              {state.removeFailed && <p role="alert">삭제하지 못했습니다. 잠시 뒤 다시 시도해 주세요.</p>}
              <div className="flex flex-wrap gap-2">
                <Button type="button" variant="destructive" className="h-11 px-4" disabled={state.removing} onClick={remove}>
                  {state.removing ? "삭제하는 중…" : "단어 전체 삭제"}
                </Button>
                <Button type="button" variant="outline" className="h-11 px-4" disabled={state.removing} onClick={cancelRemove}>
                  돌아가기
                </Button>
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
