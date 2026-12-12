"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import type { SegmentSelection } from "@/lib/selection";

/** 선택 변화가 멈춘 뒤 이만큼 기다렸다가 확정한다(모바일의 선택 핸들 드래그, 마우스 드래그 중 갱신을 건너뛴다). */
const SETTLE_MS = 250;
/** 액션 바와 화면 가장자리 사이 최소 간격 */
const EDGE = 8;

export interface ActiveSelection extends SegmentSelection {
  /** 선택 영역의 마지막 줄(뷰포트 좌표). 측정할 수 없으면 null */
  anchor: { top: number; bottom: number; left: number } | null;
}

function anchorOf(range: Range): ActiveSelection["anchor"] {
  const rects = range.getClientRects?.();
  const last = rects && rects.length > 0 ? rects[rects.length - 1] : range.getBoundingClientRect?.();
  return last ? { top: last.top, bottom: last.bottom, left: last.left } : null;
}

/**
 * 문서의 텍스트 선택을 감지해 `resolve`가 돌려주는 세그먼트 선택으로 만든다(마우스·터치 길게 누르기 모두 `selectionchange`).
 * 선택이 비거나 `resolve`가 null이면 `selection`도 null이다. 스크롤·크기 변경 때는 앵커 좌표만 다시 잰다.
 * `resolve`는 렌더마다 새로 만들어도 된다(최신 것을 쓴다).
 */
export function useTextSelection(resolve: (range: Range, selection: Selection) => SegmentSelection | null) {
  const [selection, setSelection] = useState<ActiveSelection | null>(null);
  const resolveRef = useRef(resolve);
  useEffect(() => {
    resolveRef.current = resolve;
  });
  const draggingRef = useRef(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  // 액션 바로 요청을 보낸 선택은 선택이 바뀔 때까지 액션 바를 다시 띄우지 않는다(브라우저가 포커스 이동 등으로 selectionchange를 또 보낸다).
  const shownKeyRef = useRef<string | null>(null);
  const dismissedKeyRef = useRef<string | null>(null);

  const evaluate = useCallback(() => {
    const current = window.getSelection();
    if (!current || current.rangeCount === 0 || current.isCollapsed) {
      shownKeyRef.current = dismissedKeyRef.current = null;
      return setSelection(null);
    }
    const range = current.getRangeAt(0);
    const resolved = resolveRef.current(range, current);
    const key = resolved && `${resolved.segmentId}:${resolved.startOffset}:${resolved.endOffset}`;
    if (key !== dismissedKeyRef.current) dismissedKeyRef.current = null;
    shownKeyRef.current = key;
    setSelection(resolved && key !== dismissedKeyRef.current ? { ...resolved, anchor: anchorOf(range) } : null);
  }, []);

  useEffect(() => {
    const schedule = () => {
      clearTimeout(timerRef.current);
      if (!draggingRef.current) timerRef.current = setTimeout(evaluate, SETTLE_MS);
    };
    const handlePointerDown = (event: PointerEvent) => {
      if (event.pointerType === "mouse") draggingRef.current = true;
    };
    const handlePointerUp = () => {
      if (!draggingRef.current) return;
      draggingRef.current = false;
      schedule();
    };
    const remeasure = () => {
      const current = window.getSelection();
      if (!current || current.rangeCount === 0 || current.isCollapsed) return;
      const anchor = anchorOf(current.getRangeAt(0));
      setSelection((prev) => prev && { ...prev, anchor });
    };
    document.addEventListener("selectionchange", schedule);
    document.addEventListener("pointerdown", handlePointerDown);
    document.addEventListener("pointerup", handlePointerUp);
    window.addEventListener("scroll", remeasure, { passive: true });
    window.addEventListener("resize", remeasure);
    return () => {
      clearTimeout(timerRef.current);
      document.removeEventListener("selectionchange", schedule);
      document.removeEventListener("pointerdown", handlePointerDown);
      document.removeEventListener("pointerup", handlePointerUp);
      window.removeEventListener("scroll", remeasure);
      window.removeEventListener("resize", remeasure);
    };
  }, [evaluate]);

  /** 액션 바를 숨긴다(브라우저의 선택 표시는 그대로 둔다). 다른 글을 고르거나 선택을 풀었다 다시 골라야 나타난다. */
  const dismiss = useCallback(() => {
    clearTimeout(timerRef.current);
    dismissedKeyRef.current = shownKeyRef.current;
    setSelection(null);
  }, []);

  return { selection, dismiss };
}

/** 액션 바를 선택 영역 아래에 두되 화면 안에 들어오게 하는 `fixed` 좌표. 앵커를 모르면 undefined(CSS 기본 위치). */
export function barPosition(
  anchor: ActiveSelection["anchor"],
  bar: { width: number; height: number },
  viewport: { width: number; height: number },
): { top: number; left: number } | undefined {
  if (!anchor) return undefined;
  const below = anchor.bottom + EDGE;
  const top = below + bar.height + EDGE > viewport.height ? Math.max(anchor.top - bar.height - EDGE, EDGE) : below;
  const left = Math.min(Math.max(anchor.left, EDGE), Math.max(viewport.width - bar.width - EDGE, EDGE));
  return { top, left };
}
