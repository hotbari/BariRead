"use client";

import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

import { HighlightedText } from "@/components/reader/highlighted-text";
import { ReaderEmpty } from "@/components/reader/reader-empty";
import { ReadingFooter } from "@/components/reader/reading-footer";
import { SegmentTranslation } from "@/components/reader/segment-translation";
import { SelectionActions } from "@/components/reader/selection-actions";
import type { AnalysisController } from "@/hooks/use-analysis";
import type { FullTranslationController } from "@/hooks/use-full-translation";
import { useMarkActivation } from "@/hooks/use-mark-activation";
import type { ReaderNotes } from "@/hooks/use-reader-notes";
import type { ReadingProgress } from "@/hooks/use-reading-progress";
import type { SegmentsState } from "@/hooks/use-segments";
import { useTextSelection } from "@/hooks/use-text-selection";
import type { AnnotationRead } from "@/lib/api/annotations";
import type { DocumentRead, SegmentRead } from "@/lib/api/documents";
import { groupBySegment } from "@/lib/highlight-ranges";
import { locateWebPosition, scrollDeltaFor } from "@/lib/reading-scroll";
import { resolveWebSelection } from "@/lib/selection-dom";

// 세그먼트 한 개는 목록의 자식 한 칸(스크롤 위치 계산 단위)이다. 원문 `<p>`는 `original_text`만 담아 선택 오프셋이 서버와 맞는다.
const SegmentList = memo(function SegmentList({
  segments,
  translation,
  annotations,
  focusId,
}: {
  segments: SegmentRead[];
  translation: FullTranslationController;
  annotations: Map<string, AnnotationRead[]>;
  focusId: string | null;
}) {
  return (
    <>
      {segments.map((segment) => (
        <div key={segment.id} data-segment-index={segment.segment_index} className="flex flex-col gap-2">
          <p data-segment-id={segment.id} className="text-lg leading-8 whitespace-pre-wrap [overflow-wrap:anywhere]">
            <HighlightedText text={segment.original_text} annotations={annotations.get(segment.id)} focusId={focusId} />
          </p>
          <SegmentTranslation segment={segment} translation={translation} />
        </div>
      ))}
    </>
  );
});

interface WebReaderProps {
  document: DocumentRead;
  progress: ReadingProgress;
  segments: SegmentsState;
  analysis: AnalysisController;
  translation: FullTranslationController;
  notes: ReaderNotes;
}

/**
 * 웹 아티클: 세그먼트의 원문(`original_text`)을 세그먼트 단위로 이어서 보여 주고, 스크롤 위치를 저장·복원한다.
 * 드래그로 고른 글은 액션 바를 거쳐 분석 패널로 보내거나 하이라이트·메모로 저장하며, 저장한 주석은 같은 위치에 칠해 보여 준다.
 * 번역은 켜져 있을 때만 각 문단 아래에 붙는다. 메모 목록에서 넘어왔으면 저장된 위치 대신 그 주석으로 이동한다.
 */
export function WebReader({ document: doc, progress, segments: loaded, analysis, translation, notes }: WebReaderProps) {
  const { segments, phase } = loaded;
  const [percent, setPercent] = useState(0);
  const listRef = useRef<HTMLDivElement>(null);
  const restoredRef = useRef(false);
  const { selection, dismiss } = useTextSelection((range) => (listRef.current ? resolveWebSelection(range, listRef.current) : null));
  const markActivation = useMarkActivation(notes);
  const { focus } = notes;
  const focusId = focus.state === "found" ? focus.annotationId : null;
  const focusSegmentId = focus.state === "found" ? focus.segmentId : null;
  const annotationsBySegment = useMemo(() => groupBySegment(notes.annotations.items), [notes.annotations.items]);

  const { save } = progress;
  const target = progress.initial?.type === "web" ? progress.initial : null;
  const empty = phase === "done" && segments.length === 0;
  // 메모 목록에서 주석으로 넘어온 경우 주석을 읽어 올 때까지 기다린다(저장된 위치로 먼저 스크롤했다 다시 옮기지 않도록).
  const ready = progress.loaded && segments.length > 0 && focus.state !== "pending";

  // 저장된 위치의 세그먼트가 화면에 그려진 직후, 첫 페인트 전에 그 위치로 스크롤한다(메모 목록에서 넘어오지 않은 경우).
  useLayoutEffect(() => {
    if (!ready || restoredRef.current || focusId) return;
    restoredRef.current = true;
    if (!target) return;
    const index = Math.min(target.segment_index, segments.length - 1);
    const element = listRef.current?.children[index];
    if (!element) return;
    window.scrollBy(0, scrollDeltaFor(target, element.getBoundingClientRect()));
  }, [ready, target, segments.length, focusId]);

  // 메모 목록에서 넘어온 주석으로 스크롤한다. 독서 화면이 캐시되어 다시 쓰일 때도(같은 문서에서 다른 주석으로 넘어오거나 같은 주석으로
  // 다시 넘어올 때) 움직이도록, 가야 할 주석이 바뀌거나 화면이 다시 보여 효과가 새로 실행될 때마다 이동한다.
  useLayoutEffect(() => {
    if (!ready || !focusId) return;
    restoredRef.current = true;
    const list = listRef.current;
    const element =
      list?.querySelector(`[data-annotation-ids~="${focusId}"]`) ?? list?.querySelector(`[data-segment-id="${focusSegmentId}"]`);
    element?.scrollIntoView?.({ block: "center" });
    // 라우터가 화면을 전환한 직후 스크롤을 맨 위로 되돌리는 경우가 있어(부모 효과가 자식 효과보다 나중에 돈다) 한 프레임 뒤에 한 번 더 맞춘다.
    const frame = requestAnimationFrame(() => element?.scrollIntoView?.({ block: "center" }));
    return () => cancelAnimationFrame(frame);
  }, [ready, focusId, focusSegmentId]);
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
      <div ref={listRef} className="flex flex-col gap-5 pb-8" {...markActivation}>
        <SegmentList
          segments={segments}
          translation={translation}
          annotations={annotationsBySegment}
          focusId={focusId}
        />
      </div>
      {selection && <SelectionActions selection={selection} analysis={analysis} notes={notes} dismiss={dismiss} />}
      <ReadingFooter percent={percent} />
    </>
  );
}
