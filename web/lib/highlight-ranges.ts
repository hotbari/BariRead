import type { AnnotationColor, AnnotationRead } from "@/lib/api/annotations";
import { colorOf } from "@/lib/annotation-display";
import { toUtf16Index } from "@/lib/text-offsets";

/** 세그먼트 `original_text` 안의 UTF-16 구간으로 바꾼 주석 한 건 */
export interface HighlightRange {
  id: string;
  color: AnnotationColor;
  hasNote: boolean;
  start: number;
  end: number;
}

/** 경계로 나눈 한 조각. `ids`가 비면 칠하지 않는 조각이고, 겹치면 가장 나중에 만든 주석의 색을 쓴다. */
export interface HighlightSlice {
  start: number;
  end: number;
  ids: string[];
  color: AnnotationColor | null;
  /** 이 조각에서 메모가 있는 주석이 끝난다(끝에 메모 표시를 붙인다) */
  noteEnds: boolean;
}

/**
 * 서버의 코드 포인트 오프셋을 세그먼트 글의 UTF-16 구간으로 바꾼다.
 * 위치나 선택 원문이 없거나 그 위치의 글이 선택 원문과 다르면(세그먼트가 바뀐 경우) 잘못 칠하지 않도록 null.
 */
export function annotationRange(annotation: AnnotationRead, segmentText: string): HighlightRange | null {
  const { start_offset: from, end_offset: to, selected_text: selected } = annotation;
  if (from == null || to == null || selected == null || to <= from) return null;
  const start = toUtf16Index(segmentText, from);
  const end = toUtf16Index(segmentText, to);
  if (segmentText.slice(start, end) !== selected) return null;
  return { id: annotation.id, color: colorOf(annotation.color), hasNote: Boolean(annotation.note), start, end };
}

/** 겹치는 구간을 허용하고 모든 시작·끝 경계에서 `[0, textLength)`를 조각낸다. `ranges`는 만든 순서(나중이 위)다. */
export function sliceHighlights(textLength: number, ranges: HighlightRange[]): HighlightSlice[] {
  const bounds = new Set([0, textLength]);
  for (const range of ranges) {
    bounds.add(range.start);
    bounds.add(range.end);
  }
  const points = [...bounds].filter((point) => point >= 0 && point <= textLength).sort((a, b) => a - b);
  const slices: HighlightSlice[] = [];
  for (let i = 0; i + 1 < points.length; i++) {
    const [start, end] = [points[i], points[i + 1]];
    const covering = ranges.filter((range) => range.start <= start && range.end >= end);
    slices.push({
      start,
      end,
      ids: covering.map((range) => range.id),
      color: covering.length > 0 ? covering[covering.length - 1].color : null,
      noteEnds: covering.some((range) => range.hasNote && range.end === end),
    });
  }
  return slices;
}

/** 세그먼트 id별로 모으고 각 세그먼트 안에서는 만든 순서로 둔다. 세그먼트를 모르는(null) 주석은 뺀다. */
export function groupBySegment(annotations: AnnotationRead[]): Map<string, AnnotationRead[]> {
  const groups = new Map<string, AnnotationRead[]>();
  for (const annotation of annotations) {
    if (!annotation.segment_id) continue;
    const group = groups.get(annotation.segment_id) ?? [];
    group.push(annotation);
    groups.set(annotation.segment_id, group);
  }
  for (const group of groups.values()) group.sort((a, b) => a.created_at.localeCompare(b.created_at));
  return groups;
}

const countNonSpace = (text: string) => text.replace(/\s/gu, "").length;

/**
 * PDF 한 페이지의 세그먼트들을 이어 붙였을 때 `segmentId`의 UTF-16 위치 `start`가 어디쯤인지(0~1, 공백 제외 글자 수 기준).
 * 텍스트 레이어에서 같은 글이 여러 번 나올 때 어느 것인지 고르는 데 쓴다.
 */
export function pageRatio(pageSegments: { id: string; original_text: string }[], segmentId: string, start: number): number {
  const total = pageSegments.reduce((sum, segment) => sum + countNonSpace(segment.original_text), 0) || 1;
  let before = 0;
  for (const segment of pageSegments) {
    if (segment.id === segmentId) return (before + countNonSpace(segment.original_text.slice(0, start))) / total;
    before += countNonSpace(segment.original_text);
  }
  return 0;
}
