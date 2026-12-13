import { afterEach, describe, expect, it } from "vitest";

import { annotationIdsAt, clearLayerHighlights, paintLayerHighlights, type LayerHighlight } from "@/lib/highlight-dom";

/** PDF.js 텍스트 레이어처럼 줄(조각)마다 따로 쪼갠 span을 넣은 레이어 */
function layerOf(lines: string[]) {
  const layer = document.createElement("div");
  layer.className = "textLayer";
  for (const line of lines) {
    const span = document.createElement("span");
    span.textContent = line;
    layer.append(span);
  }
  document.body.append(layer);
  return layer;
}

const highlight = (overrides: Partial<LayerHighlight> = {}): LayerHighlight => ({
  id: "a1",
  color: "YELLOW",
  hasNote: false,
  text: "quick brown",
  ratio: 0,
  ...overrides,
});
const marks = (layer: HTMLElement) =>
  Array.from(layer.querySelectorAll<HTMLElement>("mark"), (mark) => [mark.dataset.annotationIds, mark.textContent]);

afterEach(() => document.body.replaceChildren());

describe("paintLayerHighlights", () => {
  it("레이어의 공백·줄 나눔이 서버 원문과 달라도(공백 무시) 선택 원문을 찾아 여러 span에 걸쳐 칠한다", () => {
    const layer = layerOf(["The quick", "brown fox"]);

    paintLayerHighlights(layer, [highlight({ text: "quick  brown" })]);

    expect(marks(layer)).toEqual([
      ["a1", "quick"],
      ["a1", "brown"],
    ]);
    expect(layer.textContent).toBe("The quickbrown fox");
  });

  it("칠한 조각에 색과 버튼 역할·키보드 포커스를 달고, 메모가 있으면 마지막 조각에 표시한다", () => {
    const layer = layerOf(["The quick", "brown fox"]);

    paintLayerHighlights(layer, [highlight({ color: "PINK", hasNote: true })]);

    const [first, last] = Array.from(layer.querySelectorAll<HTMLElement>("mark"));
    expect(first.dataset.annotationColor).toBe("PINK");
    expect(first.getAttribute("role")).toBe("button");
    expect(first.tabIndex).toBe(0);
    expect(first.dataset.noteEnd).toBeUndefined();
    expect(last.dataset.noteEnd).toBe("true");
  });

  it("같은 글이 여러 번 나오면 ratio에 가장 가까운 것을 칠한다", () => {
    const layer = layerOf(["fox one", "fox two", "fox three"]);

    paintLayerHighlights(layer, [highlight({ text: "fox", ratio: 0.9 })]);

    expect(marks(layer)).toEqual([["a1", "fox"]]);
    expect(layer.children[2].querySelector("mark")).toBeTruthy();
    expect(layer.children[0].querySelector("mark")).toBeNull();
  });

  it("겹치는 주석은 mark를 겹쳐 싸서 두 id를 모두 찾을 수 있다", () => {
    const layer = layerOf(["The quick brown fox"]);

    paintLayerHighlights(layer, [highlight({ id: "a", text: "quick brown" }), highlight({ id: "b", text: "brown fox" })]);

    // 두 주석이 겹친 "brown"을 누르면 둘 다 나오고, 한쪽에만 속한 글은 하나만 나온다.
    const innermost = (text: string) =>
      Array.from(layer.querySelectorAll("mark")).find((mark) => mark.textContent === text && !mark.querySelector("mark"))!;
    expect(annotationIdsAt(innermost("brown"), layer).sort()).toEqual(["a", "b"]);
    expect(annotationIdsAt(layer.querySelector('mark[data-annotation-ids="a"]'), layer)).toEqual(["a"]);
    expect(annotationIdsAt(innermost(" fox"), layer)).toEqual(["b"]);
    expect(layer.textContent).toBe("The quick brown fox");
  });

  it("레이어에서 찾지 못한 글은 칠하지 않는다", () => {
    const layer = layerOf(["The quick brown fox"]);

    paintLayerHighlights(layer, [highlight({ text: "lazy dog" }), highlight({ text: "   " })]);

    expect(layer.querySelector("mark")).toBeNull();
  });

  it("다시 칠하면 이전 mark를 지우고 새로 칠한다(중복되지 않는다)", () => {
    const layer = layerOf(["The quick brown fox"]);

    paintLayerHighlights(layer, [highlight({ text: "quick" })]);
    paintLayerHighlights(layer, [highlight({ text: "fox" })]);

    expect(marks(layer)).toEqual([["a1", "fox"]]);
  });

  it("글 노드를 쪼갠 뒤에도 서로게이트 문자(이모지)가 깨지지 않는다", () => {
    const layer = layerOf(["a😀 river 𠮷b"]);

    paintLayerHighlights(layer, [highlight({ text: "😀 river 𠮷" })]);

    expect(marks(layer)).toEqual([["a1", "😀 river 𠮷"]]);
  });
});

describe("clearLayerHighlights", () => {
  it("mark를 벗기고 글 노드를 다시 합쳐 칠하기 전 구조로 되돌린다", () => {
    const layer = layerOf(["The quick brown fox"]);
    paintLayerHighlights(layer, [highlight({ text: "quick" })]);

    clearLayerHighlights(layer);

    expect(layer.querySelector("mark")).toBeNull();
    expect(layer.children[0].childNodes).toHaveLength(1);
    expect(layer.textContent).toBe("The quick brown fox");
  });
});

describe("annotationIdsAt", () => {
  it("누른 요소를 감싼 mark의 id를 안쪽부터 모으고, 공백으로 이어 붙인 id는 나눈다", () => {
    const container = document.createElement("div");
    container.innerHTML = '<p>x <mark data-annotation-ids="a b"><mark data-annotation-ids="c">y</mark></mark></p>';

    const target = container.querySelector('mark[data-annotation-ids="c"]')!;

    expect(annotationIdsAt(target, container)).toEqual(["c", "a", "b"]);
    expect(annotationIdsAt(container.querySelector("p"), container)).toEqual([]);
    expect(annotationIdsAt(null, container)).toEqual([]);
  });
});
