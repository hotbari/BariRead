"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import {
  getTodayReviews,
  recordReview,
  ReviewNotDueError,
  ReviewWordMissingError,
  type ReviewQueue,
  type ReviewRating,
} from "@/lib/api/reviews";

export type ReviewSessionState =
  | { phase: "loading" }
  | { phase: "error" }
  | {
      phase: "ready";
      queue: ReviewQueue;
      /** 지금 보고 있는 카드의 위치. `queue.items.length`면 모두 끝난 것이다. */
      index: number;
      revealed: boolean;
      submitting: boolean;
      /** 이 카드의 평가를 저장하지 못했을 때 */
      rateFailed: boolean;
      /** 직전 카드에서 평가 없이 넘어간 사유(이미 복습한 카드 등) */
      notice: string | null;
      /** 평가가 저장된 카드 수 */
      reviewed: number;
    };

export interface ReviewSession {
  state: ReviewSessionState;
  reveal: () => void;
  rate: (rating: ReviewRating) => void;
  /** 오늘의 복습 목록을 처음부터 다시 읽는다 */
  reload: () => void;
}

/** 오늘의 복습을 한 장씩 넘기는 상태. 평가 요청이 진행 중이면 다른 평가를 받지 않는다(중복 클릭 방지). */
export function useReviewSession(): ReviewSession {
  const [state, setState] = useState<ReviewSessionState>({ phase: "loading" });
  const stateRef = useRef(state);
  const submittingRef = useRef(false);
  const activeRef = useRef(true);

  useEffect(() => {
    stateRef.current = state;
  });
  useEffect(() => {
    activeRef.current = true;
    return () => {
      activeRef.current = false;
    };
  }, []);

  const reload = useCallback(() => {
    submittingRef.current = false;
    setState({ phase: "loading" });
    getTodayReviews().then(
      (queue) => {
        if (activeRef.current) setState({ phase: "ready", queue, index: 0, revealed: false, submitting: false, rateFailed: false, notice: null, reviewed: 0 });
      },
      () => {
        if (activeRef.current) setState({ phase: "error" });
      },
    );
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 마운트 시 오늘의 복습을 한 번 읽는다
    reload();
  }, [reload]);

  const reveal = useCallback(() => {
    setState((current) => (current.phase === "ready" && current.index < current.queue.items.length ? { ...current, revealed: true } : current));
  }, []);

  const rate = useCallback((rating: ReviewRating) => {
    const current = stateRef.current;
    if (submittingRef.current || current.phase !== "ready" || !current.revealed) return;
    const card = current.queue.items[current.index];
    if (!card) return;
    submittingRef.current = true;
    setState({ ...current, submitting: true, rateFailed: false });

    const advance = (notice: string | null, saved: boolean) => {
      submittingRef.current = false;
      if (!activeRef.current) return;
      setState({ ...current, index: current.index + 1, revealed: false, submitting: false, rateFailed: false, notice, reviewed: current.reviewed + (saved ? 1 : 0) });
    };
    recordReview(card.id, rating).then(
      () => advance(null, true),
      (error: unknown) => {
        // 이미 복습했거나 지워진 단어는 다시 보내도 같으므로 다음 카드로 넘어간다.
        if (error instanceof ReviewNotDueError) return advance("이미 복습한 카드입니다. 다음 카드로 넘어갑니다.", false);
        if (error instanceof ReviewWordMissingError) return advance("삭제된 단어라 건너뜁니다.", false);
        submittingRef.current = false;
        if (activeRef.current) setState({ ...current, submitting: false, rateFailed: true });
      },
    );
  }, []);

  return { state, reveal, rate, reload };
}
