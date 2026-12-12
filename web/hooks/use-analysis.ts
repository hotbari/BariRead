"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  analyzeSentence,
  analyzeWord,
  type SelectionRequest,
  type SentenceAnalysis,
  type WordAnalysis,
} from "@/lib/api/ai";
import { translateSelection, type TranslationResult } from "@/lib/api/translations";
import type { SegmentSelection } from "@/lib/selection";

export type AnalysisKind = "word" | "sentence" | "translation";

/** 사용자가 액션 바에서 누른 요청 */
export interface AnalysisTarget {
  kind: AnalysisKind;
  selection: SegmentSelection;
}

export type AnalysisResult =
  | { kind: "word"; data: WordAnalysis }
  | { kind: "sentence"; data: SentenceAnalysis }
  | { kind: "translation"; data: TranslationResult };

export type AnalysisState =
  | { phase: "idle" }
  | { phase: "loading"; target: AnalysisTarget }
  | { phase: "success"; target: AnalysisTarget; result: AnalysisResult }
  | { phase: "error"; target: AnalysisTarget; error: unknown };

export interface AnalysisController {
  state: AnalysisState;
  /** 분석을 요청한다. 같은 요청이 진행 중이면 무시하고, 다른 요청이 진행 중이면 그것을 취소한다. */
  run: (target: AnalysisTarget) => void;
  /** 실패한 요청을 같은 선택으로 다시 보낸다 */
  retry: () => void;
  /** 진행 중인 요청을 취소하고 패널을 닫는다 */
  close: () => void;
}

const keyOf = ({ kind, selection }: AnalysisTarget) =>
  `${kind}:${selection.segmentId}:${selection.startOffset}:${selection.endOffset}`;

/** 선택을 분석·저장 요청 본문으로 옮긴다. 오프셋은 선택이 이미 가진 코드 포인트 기준 값 그대로다. */
export function toSelectionRequest(documentId: string, selection: SegmentSelection): SelectionRequest {
  return {
    document_id: documentId,
    segment_id: selection.segmentId,
    selected_text: selection.text,
    start_offset: selection.startOffset,
    end_offset: selection.endOffset,
  };
}

function send(documentId: string, { kind, selection }: AnalysisTarget, signal: AbortSignal): Promise<AnalysisResult> {
  const request = toSelectionRequest(documentId, selection);
  switch (kind) {
    case "word":
      return analyzeWord(request, { signal }).then((data) => ({ kind, data }));
    case "sentence":
      return analyzeSentence(request, { signal }).then((data) => ({ kind, data }));
    case "translation":
      return translateSelection(request, { signal }).then((data) => ({ kind, data }));
  }
}

/**
 * 선택 영역 분석·번역 요청의 상태. 새 요청을 보내면 이전 요청을 취소(AbortController)하고,
 * 취소됐거나 더 새 요청이 있는 뒤에 도착한 응답은 버린다.
 */
export function useAnalysis(documentId: string): AnalysisController {
  const [state, setState] = useState<AnalysisState>({ phase: "idle" });
  const controllerRef = useRef<AbortController | null>(null);
  const loadingKeyRef = useRef<string | null>(null);

  const cancel = useCallback(() => {
    controllerRef.current?.abort();
    controllerRef.current = null;
    loadingKeyRef.current = null;
  }, []);

  const run = useCallback(
    (target: AnalysisTarget) => {
      const key = keyOf(target);
      if (loadingKeyRef.current === key) return;
      cancel();
      const controller = new AbortController();
      controllerRef.current = controller;
      loadingKeyRef.current = key;
      setState({ phase: "loading", target });

      const settle = (next: AnalysisState) => {
        if (controller.signal.aborted) return;
        controllerRef.current = null;
        loadingKeyRef.current = null;
        setState(next);
      };
      send(documentId, target, controller.signal).then(
        (result) => settle({ phase: "success", target, result }),
        (error: unknown) => settle({ phase: "error", target, error }),
      );
    },
    [documentId, cancel],
  );

  const stateRef = useRef(state);
  useEffect(() => {
    stateRef.current = state;
  });
  const retry = useCallback(() => {
    const current = stateRef.current;
    if (current.phase === "error") run(current.target);
  }, [run]);

  const close = useCallback(() => {
    cancel();
    setState({ phase: "idle" });
  }, [cancel]);

  useEffect(() => cancel, [cancel]);

  return useMemo(() => ({ state, run, retry, close }), [state, run, retry, close]);
}
