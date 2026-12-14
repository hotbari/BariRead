"use client";

import { StickyNote } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { barPosition, type ActiveSelection } from "@/hooks/use-text-selection";
import type { AnalysisController, AnalysisKind } from "@/hooks/use-analysis";
import type { ReaderNotes } from "@/hooks/use-reader-notes";
import { describeAnnotationError, type AnnotationColor } from "@/lib/api/annotations";
import { ANNOTATION_COLORS, COLOR_LABELS, COLOR_SWATCH } from "@/lib/annotation-display";
import { TRANSLATION_MAX_CHARS } from "@/lib/selection";
import { cn } from "@/lib/utils";

const ACTIONS: Record<ActiveSelection["kind"], { kind: AnalysisKind; label: string }[]> = {
  word: [{ kind: "word", label: "단어 분석" }],
  sentence: [
    { kind: "sentence", label: "문장 분석" },
    { kind: "translation", label: "번역" },
  ],
  paragraph: [{ kind: "translation", label: "번역" }],
};

type Saving = { phase: "idle" } | { phase: "saving" } | { phase: "error"; message: string };

function Bar({
  selection,
  analysis,
  notes,
  dismiss,
}: {
  selection: ActiveSelection;
  analysis: Pick<AnalysisController, "run">;
  notes: Pick<ReaderNotes, "annotations" | "openDraft" | "closeEditor">;
  dismiss: () => void;
}) {
  const barRef = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 240, height: 56 });
  const [saving, setSaving] = useState<Saving>({ phase: "idle" });
  // 저장 요청 중에 다른 글을 고르면 이 바는 새 선택의 것으로 바뀐다(부모가 key로 다시 만든다). 늦게 온 결과가 새 바를 건드리지 않게 한다.
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);
  useLayoutEffect(() => {
    const rect = barRef.current?.getBoundingClientRect();
    if (rect && rect.width > 0) setSize({ width: rect.width, height: rect.height });
  }, [selection.kind, saving.phase]);

  const position = barPosition(selection.anchor, size, { width: window.innerWidth, height: window.innerHeight });
  const note = selection.tooLong
    ? `선택한 글이 너무 깁니다(최대 ${TRANSLATION_MAX_CHARS}자). 더 짧게 선택해 주세요.`
    : selection.clipped
      ? "여러 문단에 걸친 선택은 첫 문단 부분만 사용합니다."
      : null;

  async function highlight(color: AnnotationColor) {
    setSaving({ phase: "saving" });
    try {
      await notes.annotations.create(selection, { color });
    } catch (error) {
      if (mountedRef.current) setSaving({ phase: "error", message: describeAnnotationError(error) });
      return;
    }
    if (!mountedRef.current) return;
    window.getSelection()?.removeAllRanges();
    dismiss();
  }

  const busy = saving.phase === "saving";
  return (
    <div
      ref={barRef}
      role="toolbar"
      aria-label="선택 영역 작업"
      onPointerDown={(event) => event.preventDefault()}
      onMouseDown={(event) => event.preventDefault()}
      style={position}
      className={
        "fixed z-30 flex max-w-[calc(100vw-1rem)] flex-col gap-1 rounded-lg border bg-popover p-1 text-popover-foreground shadow-md" +
        (position ? "" : " bottom-[calc(4rem+env(safe-area-inset-bottom))] left-2")
      }
    >
      {!selection.tooLong && (
        <>
          <div className="flex gap-1">
            {ACTIONS[selection.kind].map(({ kind, label }) => (
              <Button
                key={kind}
                type="button"
                variant="secondary"
                className="h-11 px-4 text-sm"
                onClick={() => {
                  notes.closeEditor();
                  analysis.run({ kind, selection });
                  dismiss();
                }}
              >
                {label}
              </Button>
            ))}
          </div>
          <div role="group" aria-label="하이라이트와 메모" className="flex flex-wrap gap-1">
            {ANNOTATION_COLORS.map((color) => (
              <Button
                key={color}
                type="button"
                variant="secondary"
                aria-label={`${COLOR_LABELS[color]} 하이라이트`}
                disabled={busy}
                className="h-11 min-w-11 flex-col gap-0.5 px-2 text-xs"
                onClick={() => void highlight(color)}
              >
                <span aria-hidden className={cn("size-4 rounded-full border border-foreground/30", COLOR_SWATCH[color])} />
                {COLOR_LABELS[color]}
              </Button>
            ))}
            <Button
              type="button"
              variant="secondary"
              disabled={busy}
              className="h-11 px-3 text-sm"
              onClick={() => {
                notes.openDraft(selection);
                dismiss();
              }}
            >
              <StickyNote aria-hidden />
              메모
            </Button>
          </div>
        </>
      )}
      {saving.phase === "saving" && (
        <p role="status" className="px-2 pb-1 text-xs text-muted-foreground">
          하이라이트를 저장하는 중입니다…
        </p>
      )}
      {saving.phase === "error" && (
        <p role="alert" className="px-2 pb-1 text-xs text-destructive [overflow-wrap:anywhere]">
          {saving.message}
        </p>
      )}
      {note && <p className="px-2 pb-1 text-xs text-muted-foreground [overflow-wrap:anywhere]">{note}</p>}
    </div>
  );
}

/**
 * 선택 영역 아래에 뜨는 작은 액션 바: 분석·번역, 색 4종 하이라이트, 메모. 누를 때만 AI를 호출하고 누를 때만 저장한다(자동 호출·저장 없음).
 * 선택을 해제하지 않도록 포인터 누름 기본 동작을 막고, 브라우저 기본 선택 메뉴(선택 위쪽)와 겹치지 않게 아래에 둔다.
 * 다른 글을 고르면 저장 중·오류 상태가 섞이지 않게 바를 새로 만든다.
 */
export function SelectionActions(props: {
  selection: ActiveSelection;
  analysis: Pick<AnalysisController, "run">;
  notes: Pick<ReaderNotes, "annotations" | "openDraft" | "closeEditor">;
  dismiss: () => void;
}) {
  const { segmentId, startOffset, endOffset } = props.selection;
  return <Bar key={`${segmentId}:${startOffset}:${endOffset}`} {...props} />;
}
