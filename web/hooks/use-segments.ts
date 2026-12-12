"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { listSegments, type DocumentRead, type SegmentRead } from "@/lib/api/documents";

const PAGE_SIZE = 500;

export interface SegmentsState {
  segments: SegmentRead[];
  phase: "loading" | "done" | "error";
  /** 화면을 바꾸지 않고 세그먼트를 다시 읽는다(번역이 늘었을 때). 실패하면 지금 목록을 유지한다. */
  reload: () => void;
}

async function loadAll(documentId: string): Promise<SegmentRead[]> {
  const loaded: SegmentRead[] = [];
  for (;;) {
    const page = await listSegments(documentId, { limit: PAGE_SIZE, offset: loaded.length });
    loaded.push(...page.items);
    if (page.items.length === 0 || loaded.length >= page.total) return loaded;
  }
}

/** 문서의 세그먼트를 한 번에 최대 500개씩 끝까지 받는다. 문서 상태(처리 완료 등)가 바뀌면 처음부터 다시 읽는다. */
export function useSegments(doc: Pick<DocumentRead, "id" | "status">): SegmentsState {
  const [state, setState] = useState<{ segments: SegmentRead[]; phase: SegmentsState["phase"] }>({
    segments: [],
    phase: "loading",
  });
  const generationRef = useRef(0);

  useEffect(() => {
    const generation = ++generationRef.current;
    loadAll(doc.id).then(
      (segments) => generation === generationRef.current && setState({ segments, phase: "done" }),
      () => generation === generationRef.current && setState((prev) => ({ ...prev, phase: "error" })),
    );
  }, [doc.id, doc.status]);

  const reload = useCallback(() => {
    const generation = ++generationRef.current;
    loadAll(doc.id).then(
      (segments) => generation === generationRef.current && setState({ segments, phase: "done" }),
      () => {},
    );
  }, [doc.id]);

  return useMemo(() => ({ ...state, reload }), [state, reload]);
}
