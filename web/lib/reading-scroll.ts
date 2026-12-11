import type { WebPosition } from "@/lib/api/reading";

export interface BlockRect {
  top: number;
  height: number;
}

/** 위치 계산의 기준선: 뷰포트 위에서 이 만큼 내려온 곳에 걸친 세그먼트를 현재 위치로 본다. */
export const REFERENCE_LINE_PX = 24;

/**
 * 위에서 아래로 쌓인 `count`개 블록 중 기준선(`line`)에 걸친 블록과 그 안에서 지나온 비율을 구한다.
 * `rectAt(i)`는 뷰포트 기준 좌표를 돌려주며, 이분 탐색이라 호출은 O(log n)번이다.
 */
export function locateWebPosition(
  count: number,
  rectAt: (index: number) => BlockRect,
  line = REFERENCE_LINE_PX,
): WebPosition | null {
  if (count === 0) return null;
  let low = 0;
  let high = count - 1;
  while (low < high) {
    const mid = Math.ceil((low + high) / 2);
    if (rectAt(mid).top <= line) low = mid;
    else high = mid - 1;
  }
  const { top, height } = rectAt(low);
  const ratio = height > 0 ? (line - top) / height : 0;
  return {
    type: "web",
    segment_index: low,
    offset_ratio: Math.round(Math.min(Math.max(ratio, 0), 1) * 100) / 100,
  };
}

/** 저장된 위치로 돌아가기 위해 `window.scrollBy`에 넘길 세로 이동량 */
export function scrollDeltaFor(position: WebPosition, rect: BlockRect, line = REFERENCE_LINE_PX): number {
  return rect.top + position.offset_ratio * rect.height - line;
}
