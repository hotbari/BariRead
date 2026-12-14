import type { AnnotationColor } from "@/lib/api/annotations";

/** PDF 텍스트 레이어에 칠할 주석 한 건 */
export interface LayerHighlight {
  id: string;
  color: AnnotationColor;
  hasNote: boolean;
  /** 선택 원문 */
  text: string;
  /** 페이지 안에서 대략 어디쯤인지(0~1). 같은 글이 여러 번 나올 때 가장 가까운 것을 고른다. */
  ratio: number;
}

const MARK_SELECTOR = "mark[data-annotation-ids]";

/** 칠해 둔 `<mark>`를 벗겨 레이어를 원래 글 노드 구조로 되돌린다. */
export function clearLayerHighlights(layer: HTMLElement) {
  for (const mark of layer.querySelectorAll(MARK_SELECTOR)) mark.replaceWith(...mark.childNodes);
  layer.normalize();
}

function textNodesOf(layer: HTMLElement): { node: Text; start: number }[] {
  const nodes: { node: Text; start: number }[] = [];
  const walker = document.createTreeWalker(layer, NodeFilter.SHOW_TEXT);
  let start = 0;
  for (let node = walker.nextNode() as Text | null; node; node = walker.nextNode() as Text | null) {
    nodes.push({ node, start });
    start += node.data.length;
  }
  return nodes;
}

/** `from`~`to`(레이어 글 기준 UTF-16 구간)에 걸친 글 노드 부분마다 `<mark>`를 씌운다. 마지막 조각을 돌려준다. */
function wrapRange(layer: HTMLElement, from: number, to: number, highlight: LayerHighlight): HTMLElement | null {
  let last: HTMLElement | null = null;
  for (const { node, start } of textNodesOf(layer)) {
    const end = start + node.data.length;
    const a = Math.max(from, start) - start;
    const b = Math.min(to, end) - start;
    if (a >= b) continue;
    const inside = a > 0 ? node.splitText(a) : node;
    if (b - a < inside.data.length) inside.splitText(b - a);
    const mark = document.createElement("mark");
    mark.dataset.annotationIds = highlight.id;
    mark.dataset.annotationColor = highlight.color;
    mark.tabIndex = 0;
    mark.setAttribute("role", "button");
    inside.replaceWith(mark);
    mark.append(inside);
    last = mark;
  }
  return last;
}

/**
 * PDF 텍스트 레이어에서 주석의 선택 원문을 찾아 칠한다. 레이어의 줄바꿈·공백은 서버가 추출한 글과 다를 수 있어
 * 공백을 모두 무시하고 찾으며, 같은 글이 여럿이면 `ratio`에 가장 가까운 것을 쓴다. 못 찾은 주석은 칠하지 않는다.
 * 겹치는 주석은 `<mark>`가 겹겹이 싸이며, 레이어의 글(`textContent`)은 바뀌지 않아 선택 계산에 영향이 없다.
 */
export function paintLayerHighlights(layer: HTMLElement, highlights: LayerHighlight[]) {
  clearLayerHighlights(layer);
  for (const highlight of highlights) {
    const full = layer.textContent ?? "";
    let stripped = "";
    const map: number[] = [];
    for (let i = 0; i < full.length; i++) {
      if (/\s/u.test(full[i])) continue;
      stripped += full[i];
      map.push(i);
    }
    const needle = highlight.text.replace(/\s/gu, "");
    if (needle === "") continue;

    let best = -1;
    let bestDistance = Infinity;
    for (let at = stripped.indexOf(needle); at !== -1; at = stripped.indexOf(needle, at + 1)) {
      const distance = Math.abs(at / (stripped.length || 1) - highlight.ratio);
      if (distance < bestDistance) [best, bestDistance] = [at, distance];
    }
    if (best === -1) continue;

    const last = wrapRange(layer, map[best], map[best + needle.length - 1] + 1, highlight);
    if (last && highlight.hasNote) last.dataset.noteEnd = "true";
  }
}

/** 클릭·키 입력이 일어난 요소를 감싼 `<mark>`들의 주석 id(안쪽부터, 중복 없이) */
export function annotationIdsAt(target: EventTarget | null, container: HTMLElement): string[] {
  const ids: string[] = [];
  for (let element = target instanceof Element ? target : null; element && element !== container; element = element.parentElement) {
    const value = (element as HTMLElement).dataset?.annotationIds;
    if (value) for (const id of value.split(" ")) if (!ids.includes(id)) ids.push(id);
  }
  return ids;
}
