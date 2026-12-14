"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { createPersonalizedExamples, type PersonalizedExamples } from "@/lib/api/ai";

export type PersonalizedExamplesState =
  | { phase: "idle" }
  | { phase: "loading" }
  | { phase: "success"; result: PersonalizedExamples }
  | { phase: "error"; error: unknown };

export interface PersonalizedExamplesController {
  state: PersonalizedExamplesState;
  /** 예문을 만든다. 요청 중이면 무시한다. 이전 결과·오류는 새 요청이 시작될 때 지운다. */
  run: () => void;
}

/**
 * 한 단어의 개인별 예문 요청 상태. `run`을 부를 때만 요청하고(자동 호출 없음), 요청 중에는 중복 호출을 무시한다.
 * 단어(`vocabularyId`)가 바뀌거나 화면이 사라지면 진행 중인 요청을 취소하고, 그 뒤에 도착한 응답은 버린다.
 */
export function usePersonalizedExamples(vocabularyId: string): PersonalizedExamplesController {
  // 상태에 단어 id를 함께 두어, 같은 화면이 다른 단어로 재사용되면 이전 단어의 결과가 보이지 않게 한다.
  const [stored, setStored] = useState<{ vocabularyId: string; state: PersonalizedExamplesState } | null>(null);
  const controllerRef = useRef<AbortController | null>(null);

  useEffect(
    () => () => {
      controllerRef.current?.abort();
      controllerRef.current = null;
    },
    [vocabularyId],
  );

  const run = useCallback(() => {
    if (controllerRef.current) return;
    const controller = new AbortController();
    controllerRef.current = controller;
    setStored({ vocabularyId, state: { phase: "loading" } });

    const settle = (state: PersonalizedExamplesState) => {
      if (controller.signal.aborted) return;
      controllerRef.current = null;
      setStored({ vocabularyId, state });
    };
    createPersonalizedExamples(vocabularyId, { signal: controller.signal }).then(
      (result) => settle({ phase: "success", result }),
      (error: unknown) => settle({ phase: "error", error }),
    );
  }, [vocabularyId]);

  const state: PersonalizedExamplesState = stored?.vocabularyId === vocabularyId ? stored.state : { phase: "idle" };
  return { state, run };
}
