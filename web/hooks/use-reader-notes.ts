"use client";

import { useCallback, useMemo, useState } from "react";

import { useAnnotations, type AnnotationsController } from "@/hooks/use-annotations";
import type { AnalysisController } from "@/hooks/use-analysis";
import type { SegmentsState } from "@/hooks/use-segments";
import type { SegmentSelection } from "@/lib/selection";

/** 독서 화면 편집 시트에 무엇을 보이는지: 선택에 새 메모를 쓰는 중, 또는 칠한 부분을 눌러 연 기존 주석들 */
export type EditorState = { mode: "draft"; selection: SegmentSelection } | { mode: "edit"; ids: string[] } | null;

/** 메모 목록에서 `?annotation=<id>`로 열었을 때 이동할 위치 */
export type FocusTarget =
  | { state: "none" }
  | { state: "pending" }
  /** 지워졌거나 세그먼트를 알 수 없어(재처리) 원문 위치를 찾을 수 없음 */
  | { state: "missing" }
  | { state: "found"; annotationId: string; segmentId: string; pageNumber: number | null };

export interface ReaderNotes {
  annotations: AnnotationsController;
  editor: EditorState;
  /** 선택을 붙잡은 채 새 메모 시트를 연다(분석 패널은 닫는다) */
  openDraft: (selection: SegmentSelection) => void;
  /** 칠한 부분의 주석들을 편집 시트로 연다(분석 패널은 닫는다) */
  openEdit: (ids: string[]) => void;
  closeEditor: () => void;
  focus: FocusTarget;
}

/** 독서 화면이 쥐는 하이라이트·메모 상태: 문서의 주석, 편집 시트, 메모 목록에서 넘어온 이동 대상 */
export function useReaderNotes(
  documentId: string,
  analysis: Pick<AnalysisController, "close">,
  segments: Pick<SegmentsState, "segments" | "phase">,
  focusAnnotationId: string | null,
): ReaderNotes {
  const annotations = useAnnotations(documentId);
  const [editor, setEditor] = useState<EditorState>(null);
  const closeAnalysis = analysis.close;

  const openDraft = useCallback(
    (selection: SegmentSelection) => {
      closeAnalysis();
      setEditor({ mode: "draft", selection });
    },
    [closeAnalysis],
  );
  const openEdit = useCallback(
    (ids: string[]) => {
      closeAnalysis();
      setEditor({ mode: "edit", ids });
    },
    [closeAnalysis],
  );
  const closeEditor = useCallback(() => setEditor(null), []);

  const focus = useMemo<FocusTarget>(() => {
    if (!focusAnnotationId) return { state: "none" };
    if (annotations.phase === "loading" || segments.phase === "loading") return { state: "pending" };
    const annotation = annotations.items.find((item) => item.id === focusAnnotationId);
    const segment = annotation?.segment_id ? segments.segments.find((s) => s.id === annotation.segment_id) : undefined;
    if (!annotation || !segment) return { state: "missing" };
    return { state: "found", annotationId: annotation.id, segmentId: segment.id, pageNumber: segment.page_number };
  }, [focusAnnotationId, annotations.phase, annotations.items, segments.phase, segments.segments]);

  // 시트에서 연 주석이 모두 지워지면 시트도 닫힌 것으로 본다.
  const visibleEditor = useMemo<EditorState>(
    () => (editor?.mode === "edit" && !annotations.items.some((item) => editor.ids.includes(item.id)) ? null : editor),
    [editor, annotations.items],
  );

  return useMemo(
    () => ({ annotations, editor: visibleEditor, openDraft, openEdit, closeEditor, focus }),
    [annotations, visibleEditor, openDraft, openEdit, closeEditor, focus],
  );
}
