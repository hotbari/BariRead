"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useVisiblePolling } from "@/hooks/use-visible-polling";
import { ApiError } from "@/lib/api/client";
import {
  getFullTranslation,
  startFullTranslation,
  type FullTranslationStatus,
  type SegmentTranslationStatus,
} from "@/lib/api/translations";

const POLL_INTERVAL_MS = 3000;

export interface FullTranslationController {
  /** 서버의 진행 상태. 아직 읽지 못했거나 읽기에 실패했으면 null */
  status: FullTranslationStatus | null;
  /** 번역 요청(POST)을 보내는 중 */
  requesting: boolean;
  /** 마지막 요청·상태 읽기의 오류(다음 성공 때 사라진다) */
  error: unknown;
  /** 번역문을 원문 아래에 보이는 중(기본은 숨김) */
  showAll: boolean;
  /** 문단별로 열려 있는지: 전체 표시 여부를 문단별 토글이 뒤집은 값 */
  isOpen: (segmentId: string) => boolean;
  segmentStatus: (segmentId: string) => SegmentTranslationStatus | undefined;
  /**
   * "전체 번역" 버튼. 아직 번역한 적 없으면 요청을 보내고 번역을 보이게 하며,
   * 이미 번역이 있으면 요청 없이 보이기·숨기기만 바꾼다.
   */
  toggleAll: () => void;
  toggleSegment: (segmentId: string) => void;
  /** 지정한 문단들을 한 번에 열거나 닫는다(PDF의 "이 페이지만 번역"). 요청은 보내지 않는다. */
  setOpen: (segmentIds: string[], open: boolean) => void;
  /** 이어서 번역하거나(기본) 실패한 문단만(`retryFailed`) 또는 지정한 문단만(`segmentIds`) 다시 번역한다 */
  start: (options?: { retryFailed?: boolean; segmentIds?: string[] }) => void;
  /** 진행 상태를 다시 읽는다(처음 읽기에 실패했을 때) */
  refresh: () => void;
}

/**
 * 문서의 문단별 전체 번역. 열 때 상태만 읽고(번역 요청 없음), RUNNING인 동안만 3초마다 진행을 읽는다(탭이 숨겨지면 중지).
 * 번역된 문단 수(`done`)가 늘거나 진행이 끝나면 `onProgress`로 알려 세그먼트의 `translation`을 다시 읽게 한다.
 */
export function useFullTranslation(documentId: string, enabled: boolean, onProgress: () => void): FullTranslationController {
  const [status, setStatus] = useState<FullTranslationStatus | null>(null);
  const [requesting, setRequesting] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [showAll, setShowAll] = useState(false);
  const [flipped, setFlipped] = useState<ReadonlySet<string>>(new Set());
  const lastRef = useRef<FullTranslationStatus | null>(null);
  const onProgressRef = useRef(onProgress);
  useEffect(() => {
    onProgressRef.current = onProgress;
  });

  const accept = useCallback((next: FullTranslationStatus) => {
    const prev = lastRef.current;
    lastRef.current = next;
    setStatus(next);
    setError(null);
    if (prev && (next.done !== prev.done || (prev.status === "RUNNING" && next.status !== "RUNNING"))) {
      onProgressRef.current();
    }
  }, []);

  const refresh = useCallback(() => {
    getFullTranslation(documentId).then(accept, (e: unknown) => setError(e));
  }, [documentId, accept]);

  useEffect(() => {
    if (enabled) refresh();
  }, [enabled, refresh]);

  useVisiblePolling(status?.status === "RUNNING", refresh, POLL_INTERVAL_MS);

  const start = useCallback(
    (options: { retryFailed?: boolean; segmentIds?: string[] } = {}) => {
      setRequesting(true);
      startFullTranslation({
        document_id: documentId,
        ...(options.retryFailed ? { retry_failed: true } : {}),
        ...(options.segmentIds ? { segment_ids: options.segmentIds } : {}),
      })
        .then(accept)
        .catch((e: unknown) => {
          // 다른 탭 등에서 이미 진행 중(409)이면 오류로 보이지 않고 진행 상태를 따라간다.
          if (e instanceof ApiError && e.status === 409) refresh();
          else setError(e);
        })
        .finally(() => setRequesting(false));
    },
    [documentId, accept, refresh],
  );

  const toggleAll = useCallback(() => {
    if (!showAll && lastRef.current?.status === "NOT_STARTED") start();
    setShowAll((value) => !value);
    setFlipped(new Set());
  }, [showAll, start]);

  const setOpen = useCallback(
    (segmentIds: string[], open: boolean) => {
      // 열림은 showAll을 문단별로 뒤집은 값이므로, 원하는 값이 showAll과 다를 때만 뒤집어 둔다.
      setFlipped((prev) => {
        const next = new Set(prev);
        for (const id of segmentIds) {
          if (open !== showAll) next.add(id);
          else next.delete(id);
        }
        return next;
      });
    },
    [showAll],
  );

  const toggleSegment = useCallback((segmentId: string) => {
    setFlipped((prev) => {
      const next = new Set(prev);
      if (!next.delete(segmentId)) next.add(segmentId);
      return next;
    });
  }, []);

  const statusById = useMemo(() => new Map(status?.segments.map((s) => [s.segment_id, s.status])), [status]);

  return useMemo(
    () => ({
      status,
      requesting,
      error,
      showAll,
      isOpen: (segmentId) => showAll !== flipped.has(segmentId),
      segmentStatus: (segmentId) => statusById.get(segmentId),
      toggleAll,
      toggleSegment,
      setOpen,
      start,
      refresh,
    }),
    [status, requesting, error, showAll, flipped, statusById, toggleAll, toggleSegment, setOpen, start, refresh],
  );
}
