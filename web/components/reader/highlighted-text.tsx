import type { AnnotationRead } from "@/lib/api/annotations";
import { annotationRange, sliceHighlights, type HighlightRange } from "@/lib/highlight-ranges";

/**
 * 세그먼트 원문에 주석을 칠한 결과. 칠한 조각은 `<mark>`로 감싸되 글 자체(`textContent`)는 원문 그대로라
 * 선택 오프셋 계산이 바뀌지 않는다. 겹치는 주석은 조각마다 id를 모두 달고(`data-annotation-ids`) 나중에 만든 것의 색을 쓴다.
 * 위치가 원문과 맞지 않는 주석은 칠하지 않는다.
 */
export function HighlightedText({
  text,
  annotations,
  focusId,
}: {
  text: string;
  annotations: AnnotationRead[] | undefined;
  focusId?: string | null;
}) {
  const ranges = (annotations ?? []).map((a) => annotationRange(a, text)).filter((r): r is HighlightRange => r !== null);
  if (ranges.length === 0) return <>{text}</>;
  return (
    <>
      {sliceHighlights(text.length, ranges).map((slice) => {
        const part = text.slice(slice.start, slice.end);
        if (slice.ids.length === 0) return part;
        return (
          <mark
            key={slice.start}
            role="button"
            tabIndex={0}
            data-annotation-ids={slice.ids.join(" ")}
            data-annotation-color={slice.color}
            data-note-end={slice.noteEnds ? "true" : undefined}
            data-focused={focusId && slice.ids.includes(focusId) ? "true" : undefined}
          >
            {part}
          </mark>
        );
      })}
    </>
  );
}
