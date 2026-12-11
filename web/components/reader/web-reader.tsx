"use client";

import { memo, useEffect, useLayoutEffect, useRef, useState } from "react";

import { ReaderEmpty } from "@/components/reader/reader-empty";
import { ReadingFooter } from "@/components/reader/reading-footer";
import type { ReadingProgress } from "@/hooks/use-reading-progress";
import { listSegments, type DocumentRead, type SegmentRead } from "@/lib/api/documents";
import { locateWebPosition, scrollDeltaFor } from "@/lib/reading-scroll";

const PAGE_SIZE = 500;

type Phase = "loading" | "done" | "error";

const SegmentList = memo(function SegmentList({ segments }: { segments: SegmentRead[] }) {
  return (
    <>
      {segments.map((segment) => (
        <p
          key={segment.id}
          data-segment-index={segment.segment_index}
          className="text-lg leading-8 whitespace-pre-wrap [overflow-wrap:anywhere]"
        >
          {segment.original_text}
        </p>
      ))}
    </>
  );
});

/** 웹 아티클: 세그먼트의 원문(`original_text`)을 세그먼트 단위로 이어서 보여 주고, 스크롤 위치를 저장·복원한다. */
export function WebReader({ document: doc, progress }: { document: DocumentRead; progress: ReadingProgress }) {
  const [segments, setSegments] = useState<SegmentRead[]>([]);
  const [phase, setPhase] = useState<Phase>("loading");
  const [percent, setPercent] = useState(0);
  const listRef = useRef<HTMLDivElement>(null);
  const restoredRef = useRef(false);

  // 상태가 바뀌면(처리 완료 등) 세그먼트를 처음부터 다시 읽는다. 한 번에 최대 500개씩 끝까지 이어 받는다.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const loaded: SegmentRead[] = [];
        for (;;) {
          const page = await listSegments(doc.id, { limit: PAGE_SIZE, offset: loaded.length });
          loaded.push(...page.items);
          if (cancelled) return;
          if (page.items.length === 0 || loaded.length >= page.total) break;
        }
        setSegments(loaded);
        setPhase("done");
      } catch {
        if (!cancelled) setPhase("error");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [doc.id, doc.status]);

  const { save } = progress;
  const target = progress.initial?.type === "web" ? progress.initial : null;
  const empty = phase === "done" && segments.length === 0;
  const ready = progress.loaded && segments.length > 0;

  // 저장된 위치의 세그먼트가 화면에 그려진 직후, 첫 페인트 전에 그 위치로 스크롤한다.
  useLayoutEffect(() => {
    if (!ready || restoredRef.current) return;
    restoredRef.current = true;
    if (!target) return;
    const index = Math.min(target.segment_index, segments.length - 1);
    const element = listRef.current?.children[index];
    if (!element) return;
    window.scrollBy(0, scrollDeltaFor(target, element.getBoundingClientRect()));
  }, [ready, target, segments.length]);

  useEffect(() => {
    if (!ready) return;
    const list = listRef.current;
    if (!list) return;
    let frame = 0;
    const locate = () => {
      const position = locateWebPosition(list.children.length, (i) => list.children[i].getBoundingClientRect());
      if (position) setPercent((position.segment_index + position.offset_ratio) / list.children.length);
      return position;
    };
    const handleScroll = () => {
      frame ||= requestAnimationFrame(() => {
        frame = 0;
        const position = locate();
        if (position) save(position);
      });
    };
    locate();
    window.addEventListener("scroll", handleScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", handleScroll);
      cancelAnimationFrame(frame);
    };
  }, [ready, save]);

  if (phase === "error") {
    return (
      <p role="alert" className="text-sm text-destructive">
        본문을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.
      </p>
    );
  }
  if (empty) return <ReaderEmpty document={doc} />;
  if (!ready) {
    return (
      <p role="status" className="text-sm text-muted-foreground">
        본문을 불러오는 중입니다…
      </p>
    );
  }

  return (
    <>
      <div ref={listRef} className="flex flex-col gap-5 pb-8">
        <SegmentList segments={segments} />
      </div>
      <ReadingFooter percent={percent} />
    </>
  );
}
