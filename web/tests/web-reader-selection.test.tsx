import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ listSegments: vi.fn() }));
vi.mock("@/lib/api/documents", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/documents")>()),
  ...api,
}));

import { idleAnalysis, idleTranslation, WebReaderHarness } from "./reader-harness";
import type { DocumentRead, SegmentRead } from "@/lib/api/documents";

const doc: DocumentRead = {
  id: "d1",
  title: "Article",
  author: null,
  source_url: null,
  document_type: "WEB",
  source_language: "en",
  status: "READY",
  created_at: "2026-12-01T09:00:00Z",
};
const segment = (i: number, text: string, translation: string | null = null): SegmentRead => ({
  id: `s${i}`,
  segment_index: i,
  page_number: null,
  original_text: text,
  translation,
  start_offset: null,
  end_offset: null,
});
const progress = { loaded: true, initial: null, save: vi.fn() };

/** `container` 안의 글 노드에서 `needle` 위치를 드래그 선택한 것처럼 만든다 */
function selectText(container: HTMLElement, needle: string) {
  const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode() as Text | null; node; node = walker.nextNode() as Text | null) {
    const start = node.data.indexOf(needle);
    if (start !== -1) return selectRange(node, start, node, start + needle.length);
  }
  throw new Error(`"${needle}"을 담은 글 노드가 없다`);
}
function selectRange(startNode: Node, start: number, endNode: Node, end: number) {
  const range = document.createRange();
  range.setStart(startNode, start);
  range.setEnd(endNode, end);
  const selection = window.getSelection()!;
  selection.removeAllRanges();
  selection.addRange(range);
  document.dispatchEvent(new Event("selectionchange"));
}

async function renderReader(segments: SegmentRead[], analysis = idleAnalysis(), translation = idleTranslation()) {
  api.listSegments.mockResolvedValue({ items: segments, total: segments.length });
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({ top: 0, bottom: 0, height: 100 } as DOMRect);
  vi.stubGlobal("scrollBy", vi.fn());
  render(<WebReaderHarness document={doc} progress={progress} analysis={analysis} translation={translation} />);
  await screen.findByText(segments[0].original_text);
  return analysis;
}

beforeEach(() => api.listSegments.mockReset());
afterEach(() => {
  window.getSelection()?.removeAllRanges();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("웹 본문 텍스트 선택", () => {
  it("한 단어를 고르면 '단어 분석'만 나오고, 누르기 전에는 AI를 부르지 않는다", async () => {
    const analysis = await renderReader([segment(0, "The river bank flows.")]);

    selectText(screen.getByText("The river bank flows."), "river");

    const bar = await screen.findByRole("toolbar", { name: "선택 영역 작업" });
    expect(Array.from(bar.querySelectorAll("button"))
        .filter((b) => !b.closest('[role="group"]'))
        .map((b) => b.textContent)).toEqual(["단어 분석"]);
    expect(analysis.run).not.toHaveBeenCalled();
  });

  it("'단어 분석'을 누르면 세그먼트·선택·오프셋으로 분석을 요청하고 액션 바는 사라진다", async () => {
    const analysis = await renderReader([segment(0, "x"), segment(1, "The river bank flows.")]);
    selectText(screen.getByText("The river bank flows."), "river");

    await userEvent.setup().click(await screen.findByRole("button", { name: "단어 분석" }));

    expect(analysis.run).toHaveBeenCalledTimes(1);
    expect(analysis.run).toHaveBeenCalledWith({
      kind: "word",
      selection: expect.objectContaining({ segmentId: "s1", text: "river", startOffset: 4, endOffset: 9, kind: "word" }),
    });
    expect(screen.queryByRole("toolbar")).toBeNull();
  });

  it("요청을 보낸 선택은 브라우저가 selectionchange를 또 보내도 다시 띄우지 않고, 다른 글을 고르면 다시 나타난다", async () => {
    await renderReader([segment(0, "The river bank flows slowly.")]);
    const paragraph = screen.getByText("The river bank flows slowly.");
    selectText(paragraph, "river");
    await userEvent.setup().click(await screen.findByRole("button", { name: "단어 분석" }));

    document.dispatchEvent(new Event("selectionchange"));
    await new Promise((r) => setTimeout(r, 400));
    expect(screen.queryByRole("toolbar")).toBeNull();

    selectText(paragraph, "slowly");
    expect(await screen.findByRole("toolbar")).toBeTruthy();
  });

  it("한 문장을 고르면 '문장 분석'과 '번역'이 나온다", async () => {
    const analysis = await renderReader([segment(0, "It rained. The river bank flows slowly.")]);
    selectText(screen.getByText("It rained. The river bank flows slowly."), "The river bank flows slowly.");

    const bar = await screen.findByRole("toolbar");
    expect(Array.from(bar.querySelectorAll("button"))
        .filter((b) => !b.closest('[role="group"]'))
        .map((b) => b.textContent)).toEqual(["문장 분석", "번역"]);

    await userEvent.setup().click(screen.getByRole("button", { name: "번역" }));
    expect(analysis.run).toHaveBeenCalledWith({
      kind: "translation",
      selection: expect.objectContaining({ kind: "sentence", startOffset: 11, endOffset: 39 }),
    });
  });

  it("문장이 둘 이상이면 문단으로 보고 '번역'만 제공한다", async () => {
    await renderReader([segment(0, "It rained. We stayed home all day.")]);
    selectText(screen.getByText("It rained. We stayed home all day."), "It rained. We stayed home all day.");

    const bar = await screen.findByRole("toolbar");
    expect(Array.from(bar.querySelectorAll("button"))
        .filter((b) => !b.closest('[role="group"]'))
        .map((b) => b.textContent)).toEqual(["번역"]);
  });

  it("앞에 이모지(서로게이트 쌍)가 있어도 오프셋은 코드 포인트 기준으로 보낸다", async () => {
    const analysis = await renderReader([segment(0, "😀😀 river bank")]);
    selectText(screen.getByText("😀😀 river bank"), "river");

    await userEvent.setup().click(await screen.findByRole("button", { name: "단어 분석" }));

    expect(analysis.run).toHaveBeenCalledWith({
      kind: "word",
      selection: expect.objectContaining({ text: "river", startOffset: 3, endOffset: 8 }),
    });
  });

  it("여러 문단에 걸쳐 고르면 첫 문단 부분만 쓰고 그렇게 안내한다", async () => {
    const analysis = await renderReader([segment(0, "First paragraph ends here."), segment(1, "Second paragraph starts.")]);
    const first = screen.getByText("First paragraph ends here.");
    const second = screen.getByText("Second paragraph starts.");
    selectRange(first.firstChild!, 6, second.firstChild!, 6);

    const bar = await screen.findByRole("toolbar");
    expect(bar.textContent).toContain("첫 문단 부분만");
    await userEvent.setup().click(screen.getByRole("button", { name: "번역" }));

    expect(analysis.run).toHaveBeenCalledWith({
      kind: "translation",
      selection: expect.objectContaining({ segmentId: "s0", text: "paragraph ends here.", clipped: true, kind: "sentence" }),
    });
  });

  it("문단 전체를 삼중 클릭처럼 고르면(끝이 다음 문단 맨 앞) 여러 문단으로 세지 않는다", async () => {
    await renderReader([segment(0, "First paragraph ends here."), segment(1, "Second paragraph starts.")]);
    const first = screen.getByText("First paragraph ends here.");
    const second = screen.getByText("Second paragraph starts.");
    selectRange(first.firstChild!, 0, second.firstChild!, 0);

    const bar = await screen.findByRole("toolbar");
    expect(bar.textContent).not.toContain("첫 문단 부분만");
  });

  it("번역문 안의 글이나 글자가 없는 선택에는 액션 바를 띄우지 않는다", async () => {
    await renderReader([segment(0, "Hello world.", "안녕 세계."), segment(1, " — ")], idleAnalysis(), idleTranslation({ isOpen: () => true }));
    selectText(screen.getByText(/안녕 세계/), "안녕");
    await new Promise((r) => setTimeout(r, 400));
    expect(screen.queryByRole("toolbar")).toBeNull();

    selectText(screen.getByText("—", { exact: false }), "—");
    await new Promise((r) => setTimeout(r, 400));
    expect(screen.queryByRole("toolbar")).toBeNull();
  });

  it("선택이 풀리면 액션 바가 사라진다", async () => {
    await renderReader([segment(0, "The river bank flows.")]);
    selectText(screen.getByText("The river bank flows."), "river");
    await screen.findByRole("toolbar");

    window.getSelection()!.removeAllRanges();
    document.dispatchEvent(new Event("selectionchange"));

    await vi.waitFor(() => expect(screen.queryByRole("toolbar")).toBeNull());
  });

  it("액션 바 위에서 포인터를 누르면 선택이 풀리지 않도록 기본 동작을 막는다", async () => {
    await renderReader([segment(0, "The river bank flows.")]);
    selectText(screen.getByText("The river bank flows."), "river");
    const bar = await screen.findByRole("toolbar");

    const event = new MouseEvent("mousedown", { bubbles: true, cancelable: true });
    bar.dispatchEvent(event);

    expect(event.defaultPrevented).toBe(true);
  });
});
