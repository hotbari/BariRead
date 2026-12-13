"use client";

import type { KeyboardEvent, MouseEvent } from "react";

import type { ReaderNotes } from "@/hooks/use-reader-notes";
import { annotationIdsAt } from "@/lib/highlight-dom";

/**
 * 본문에서 칠한 부분(`<mark>`)을 누르거나 Enter·Space를 누르면 그 부분의 주석들을 편집 시트로 연다.
 * 드래그로 글을 고르고 손을 뗀 클릭은 선택 동작이므로 열지 않는다. 이벤트는 본문 컨테이너에서 한 번에 받는다.
 */
export function useMarkActivation(notes: Pick<ReaderNotes, "openEdit">) {
  const open = (target: EventTarget | null, container: HTMLElement) => {
    const ids = annotationIdsAt(target, container);
    if (ids.length > 0) notes.openEdit(ids);
    return ids.length > 0;
  };
  return {
    onClick: (event: MouseEvent<HTMLElement>) => {
      if (window.getSelection()?.isCollapsed === false) return;
      open(event.target, event.currentTarget);
    },
    onKeyDown: (event: KeyboardEvent<HTMLElement>) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      if (event.target instanceof Element && event.target.tagName === "MARK" && open(event.target, event.currentTarget)) {
        event.preventDefault();
      }
    },
  };
}
