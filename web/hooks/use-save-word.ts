"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import type { SelectionRequest, WordAnalysis } from "@/lib/api/ai";
import { deleteVocabulary, saveWord, type SaveOutcome } from "@/lib/api/vocabulary";

export type SaveState =
  | { phase: "idle" }
  | { phase: "saving" }
  | { phase: "error"; error: unknown }
  | {
      phase: "saved";
      outcome: SaveOutcome;
      vocabularyId: string;
      /** 저장 취소 확인 문구를 보여 주는 중 */
      confirming: boolean;
      removing: boolean;
      removeFailed: boolean;
    };

export interface SaveController {
  state: SaveState;
  save: () => void;
  /** 저장 취소는 단어 전체 삭제라서 먼저 확인을 받는다 */
  askRemove: () => void;
  cancelRemove: () => void;
  remove: () => void;
}

const IDLE: SaveState = { phase: "idle" };

/**
 * 단어 분석 결과(`analysis`) 하나의 저장 상태. 상태는 그 결과 객체에 묶여 있어서, 다른 선택의 새 분석 결과가 오면
 * 진행 중이던 저장 요청을 취소하고 idle로 돌아간다(이전 요청의 응답이 새 패널에 섞이지 않는다).
 */
export function useSaveWord(selection: SelectionRequest, analysis: WordAnalysis): SaveController {
  const [slot, setSlot] = useState<{ owner: WordAnalysis; state: SaveState }>({ owner: analysis, state: IDLE });
  const state = slot.owner === analysis ? slot.state : IDLE;
  const stateRef = useRef(state);
  const controllerRef = useRef<AbortController | null>(null);
  const busyRef = useRef(false);

  useEffect(() => {
    stateRef.current = state;
  });
  useEffect(
    () => () => {
      controllerRef.current?.abort();
      controllerRef.current = null;
      busyRef.current = false;
    },
    [analysis],
  );

  const update = useCallback((next: SaveState) => setSlot({ owner: analysis, state: next }), [analysis]);

  const save = useCallback(() => {
    if (busyRef.current || stateRef.current.phase === "saved") return;
    busyRef.current = true;
    const controller = new AbortController();
    controllerRef.current = controller;
    update({ phase: "saving" });
    const settle = (next: SaveState) => {
      if (controller.signal.aborted) return;
      busyRef.current = false;
      update(next);
    };
    saveWord(selection, analysis, { signal: controller.signal }).then(
      (result) =>
        settle({ phase: "saved", outcome: result.outcome, vocabularyId: result.vocabulary.id, confirming: false, removing: false, removeFailed: false }),
      (error: unknown) => settle({ phase: "error", error }),
    );
  }, [selection, analysis, update]);

  const patchSaved = useCallback(
    (patch: { confirming?: boolean; removing?: boolean; removeFailed?: boolean }) => {
      const current = stateRef.current;
      if (current.phase === "saved") update({ ...current, ...patch });
    },
    [update],
  );

  const remove = useCallback(() => {
    const current = stateRef.current;
    if (busyRef.current || current.phase !== "saved") return;
    busyRef.current = true;
    patchSaved({ removing: true, removeFailed: false });
    deleteVocabulary(current.vocabularyId).then(
      () => {
        busyRef.current = false;
        update(IDLE);
      },
      () => {
        busyRef.current = false;
        patchSaved({ removing: false, removeFailed: true });
      },
    );
  }, [patchSaved, update]);

  return {
    state,
    save,
    askRemove: useCallback(() => patchSaved({ confirming: true, removeFailed: false }), [patchSaved]),
    cancelRemove: useCallback(() => patchSaved({ confirming: false, removeFailed: false }), [patchSaved]),
    remove,
  };
}
