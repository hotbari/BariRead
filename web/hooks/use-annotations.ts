"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { toSelectionRequest } from "@/hooks/use-analysis";
import {
  AnnotationNotFoundError,
  createAnnotation,
  deleteAnnotation,
  listAnnotations,
  updateAnnotation,
  type AnnotationColor,
  type AnnotationRead,
  type AnnotationUpdate,
} from "@/lib/api/annotations";
import type { SegmentSelection } from "@/lib/selection";

export interface AnnotationsController {
  phase: "loading" | "done" | "error";
  /** 서버가 돌려준 읽는 순서(새로 만든 것은 끝에 붙는다) */
  items: AnnotationRead[];
  /** 선택에 하이라이트(와 선택한 메모)를 저장한다. 실패하면 오류를 던진다. */
  create: (selection: SegmentSelection, options?: { color?: AnnotationColor; note?: string | null }) => Promise<AnnotationRead>;
  update: (id: string, patch: AnnotationUpdate) => Promise<AnnotationRead>;
  /** 이미 지워진(404) 주석을 지우는 것도 성공으로 본다. */
  remove: (id: string) => Promise<void>;
  reload: () => void;
}

/**
 * 문서의 하이라이트·메모를 한 번에 끝까지 읽고, 만들기·고치기·지우기 결과를 목록에 바로 반영한다.
 * 저장은 호출한 쪽이 누를 때만 일어난다(자동 저장 없음). 다시 읽는 사이 도착한 옛 목록은 버린다.
 */
export function useAnnotations(documentId: string): AnnotationsController {
  const [state, setState] = useState<{ items: AnnotationRead[]; phase: AnnotationsController["phase"] }>({
    items: [],
    phase: "loading",
  });
  const generationRef = useRef(0);

  const fetchAll = useCallback(() => {
    const generation = ++generationRef.current;
    listAnnotations(documentId).then(
      (items) => generation === generationRef.current && setState({ items, phase: "done" }),
      () => generation === generationRef.current && setState((prev) => ({ ...prev, phase: "error" })),
    );
  }, [documentId]);

  useEffect(() => {
    fetchAll();
  }, [fetchAll]);

  const create = useCallback<AnnotationsController["create"]>(
    async (selection, options) => {
      const created = await createAnnotation(toSelectionRequest(documentId, selection), options);
      setState((prev) => ({ ...prev, items: [...prev.items, created] }));
      return created;
    },
    [documentId],
  );

  const dropLocally = useCallback((id: string) => {
    setState((prev) => ({ ...prev, items: prev.items.filter((item) => item.id !== id) }));
  }, []);

  const update = useCallback<AnnotationsController["update"]>(
    async (id, patch) => {
      try {
        const updated = await updateAnnotation(id, patch);
        setState((prev) => ({ ...prev, items: prev.items.map((item) => (item.id === id ? updated : item)) }));
        return updated;
      } catch (error) {
        if (error instanceof AnnotationNotFoundError) dropLocally(id);
        throw error;
      }
    },
    [dropLocally],
  );

  const remove = useCallback<AnnotationsController["remove"]>(
    async (id) => {
      try {
        await deleteAnnotation(id);
      } catch (error) {
        if (!(error instanceof AnnotationNotFoundError)) throw error;
      }
      dropLocally(id);
    },
    [dropLocally],
  );

  const reload = useCallback(() => {
    setState((prev) => ({ ...prev, phase: "loading" }));
    fetchAll();
  }, [fetchAll]);

  return useMemo(() => ({ ...state, create, update, remove, reload }), [state, create, update, remove, reload]);
}
