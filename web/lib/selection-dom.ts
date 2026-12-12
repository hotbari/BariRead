import { buildSegmentSelection, locateInSegments, type SegmentSelection } from "@/lib/selection";

/** `container` 시작부터 (`node`, `offset`)까지의 글자 수(UTF-16) */
function offsetWithin(container: Node, node: Node, offset: number): number {
  const range = document.createRange();
  range.selectNodeContents(container);
  range.setEnd(node, offset);
  return range.toString().length;
}

/**
 * 웹 본문에서 드래그한 범위를 세그먼트 안의 선택으로 바꾼다. 세그먼트 문단은 `data-segment-id`를 가진 요소이고
 * 그 안에는 `original_text` 글 노드만 있다(번역 등 다른 글은 문단 밖). 선택이 여러 문단에 걸치면 첫 문단 부분만 쓴다.
 */
export function resolveWebSelection(range: Range, root: HTMLElement): SegmentSelection | null {
  const parts: { element: HTMLElement; text: string; start: number; end: number }[] = [];
  for (const element of root.querySelectorAll<HTMLElement>("[data-segment-id]")) {
    if (!range.intersectsNode(element)) continue;
    const text = element.textContent ?? "";
    const start = element.contains(range.startContainer) ? offsetWithin(element, range.startContainer, range.startOffset) : 0;
    const end = element.contains(range.endContainer) ? offsetWithin(element, range.endContainer, range.endOffset) : text.length;
    // 삼중 클릭처럼 범위 끝이 다음 문단의 맨 앞에 닿기만 한 경우는 그 문단에 걸친 것으로 세지 않는다.
    if (start < end) parts.push({ element, text, start, end });
  }
  const first = parts[0];
  if (!first) return null;
  return buildSegmentSelection(first.element.dataset.segmentId!, first.text, first.start, first.end, parts.length > 1);
}

/**
 * PDF 텍스트 레이어에서 고른 글(`selectedText`)을 현재 페이지의 세그먼트에서 찾아 선택으로 바꾼다.
 * 레이어 밖에 걸친 범위나 세그먼트에서 찾지 못한 글은 null.
 */
export function resolvePdfSelection(
  range: Range,
  selectedText: string,
  layer: HTMLElement,
  pageSegments: { id: string; original_text: string }[],
): SegmentSelection | null {
  if (!layer.contains(range.startContainer) || !layer.contains(range.endContainer)) return null;
  const before = document.createRange();
  before.selectNodeContents(layer);
  before.setEnd(range.startContainer, range.startOffset);
  const layerLength = (layer.textContent ?? "").replace(/\s/gu, "").length || 1;
  const ratio = before.toString().replace(/\s/gu, "").length / layerLength;

  const found = locateInSegments(selectedText, pageSegments, ratio);
  if (!found) return null;
  return buildSegmentSelection(found.segmentId, found.segmentText, found.start, found.end, false);
}
