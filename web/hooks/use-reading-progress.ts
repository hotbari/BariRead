"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  createReadingSession,
  getReadingPosition,
  updateReadingSession,
  type ReadingPosition,
  type ReadingSessionRead,
} from "@/lib/api/reading";

const SAVE_DEBOUNCE_MS = 1500;

export interface ReadingProgress {
  /** 저장된 위치를 읽는 요청이 끝났는지(실패해도 true) */
  loaded: boolean;
  /** 문서를 다시 열었을 때 복원할 위치. 기록이 없으면 null */
  initial: ReadingPosition | null;
  /** 위치를 알린다. 디바운스해서 한 번에 PATCH하고, 직전 저장과 같으면 보내지 않는다. */
  save: (position: ReadingPosition) => void;
}

/**
 * 문서를 열 때 독서 세션을 한 번 만들고(POST), 이후 위치는 같은 세션에 PATCH한다.
 * 마운트 때 마지막 위치(`reading-position`)를 읽어 `initial`로 돌려준다.
 * 탭이 숨겨지거나 화면을 떠나면 대기 중인 위치를 바로 저장한다.
 */
export function useReadingProgress(documentId: string): ReadingProgress {
  const [state, setState] = useState<{ loaded: boolean; initial: ReadingPosition | null }>({
    loaded: false,
    initial: null,
  });
  // Strict Mode에서 effect가 두 번 돌아도 세션은 한 번만 만든다.
  const sessionRef = useRef<Promise<ReadingSessionRead | null> | null>(null);
  const pendingRef = useRef<ReadingPosition | null>(null);
  const lastSavedRef = useRef<string | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => {
    sessionRef.current ??= createReadingSession(documentId).catch(() => null);
    let cancelled = false;
    getReadingPosition(documentId)
      .catch(() => null)
      .then((initial) => {
        if (cancelled) return;
        lastSavedRef.current = initial && JSON.stringify(initial);
        setState({ loaded: true, initial });
      });
    return () => {
      cancelled = true;
    };
  }, [documentId]);

  const flush = useCallback(async () => {
    clearTimeout(timerRef.current);
    const position = pendingRef.current;
    pendingRef.current = null;
    if (!position) return;
    const key = JSON.stringify(position);
    if (key === lastSavedRef.current) return;
    try {
      const session = await sessionRef.current;
      if (!session) return;
      await updateReadingSession(session.id, position);
      lastSavedRef.current = key;
    } catch {
      // 저장 실패는 독서를 막지 않는다. 다음 위치 변경 때 다시 시도한다.
    }
  }, []);

  const save = useCallback(
    (position: ReadingPosition) => {
      pendingRef.current = position;
      clearTimeout(timerRef.current);
      timerRef.current = setTimeout(flush, SAVE_DEBOUNCE_MS);
    },
    [flush],
  );

  useEffect(() => {
    const handleHide = () => {
      if (document.visibilityState === "hidden") void flush();
    };
    document.addEventListener("visibilitychange", handleHide);
    window.addEventListener("pagehide", flush);
    return () => {
      document.removeEventListener("visibilitychange", handleHide);
      window.removeEventListener("pagehide", flush);
      void flush();
    };
  }, [flush]);

  return useMemo(() => ({ loaded: state.loaded, initial: state.initial, save }), [state, save]);
}
