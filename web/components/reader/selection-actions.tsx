"use client";

import { useLayoutEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { barPosition, type ActiveSelection } from "@/hooks/use-text-selection";
import type { AnalysisKind } from "@/hooks/use-analysis";
import { TRANSLATION_MAX_CHARS } from "@/lib/selection";

const ACTIONS: Record<ActiveSelection["kind"], { kind: AnalysisKind; label: string }[]> = {
  word: [{ kind: "word", label: "단어 분석" }],
  sentence: [
    { kind: "sentence", label: "문장 분석" },
    { kind: "translation", label: "번역" },
  ],
  paragraph: [{ kind: "translation", label: "번역" }],
};

/**
 * 선택 영역 아래에 뜨는 작은 액션 바. 누를 때만 AI를 호출한다(자동 호출 없음).
 * 선택을 해제하지 않도록 포인터 누름 기본 동작을 막고, 브라우저 기본 선택 메뉴(선택 위쪽)와 겹치지 않게 아래에 둔다.
 */
export function SelectionActions({
  selection,
  onAction,
}: {
  selection: ActiveSelection;
  onAction: (kind: AnalysisKind) => void;
}) {
  const barRef = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 240, height: 56 });
  useLayoutEffect(() => {
    const rect = barRef.current?.getBoundingClientRect();
    if (rect && rect.width > 0) setSize({ width: rect.width, height: rect.height });
  }, [selection.kind]);

  const position = barPosition(selection.anchor, size, { width: window.innerWidth, height: window.innerHeight });
  const note = selection.tooLong
    ? `선택한 글이 너무 깁니다(최대 ${TRANSLATION_MAX_CHARS}자). 더 짧게 선택해 주세요.`
    : selection.clipped
      ? "여러 문단에 걸친 선택은 첫 문단 부분만 사용합니다."
      : null;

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
        <div className="flex gap-1">
          {ACTIONS[selection.kind].map(({ kind, label }) => (
            <Button key={kind} type="button" variant="secondary" className="h-11 px-4 text-sm" onClick={() => onAction(kind)}>
              {label}
            </Button>
          ))}
        </div>
      )}
      {note && <p className="px-2 pb-1 text-xs text-muted-foreground [overflow-wrap:anywhere]">{note}</p>}
    </div>
  );
}
