import type { AnnotationRead } from "@/lib/api/annotations";

/** 세그먼트 `s1`의 `[start, end)`(코드 포인트 기준)에 `text`를 칠한 주석 */
export const annotation = (overrides: Partial<AnnotationRead> = {}): AnnotationRead => ({
  id: "a1",
  document_id: "d1",
  segment_id: "s1",
  annotation_type: "HIGHLIGHT",
  selected_text: "river",
  start_offset: 4,
  end_offset: 9,
  color: "YELLOW",
  note: null,
  created_at: "2026-12-13T09:00:00Z",
  ...overrides,
});
