import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const documents = vi.hoisted(() => ({ listSegments: vi.fn() }));
vi.mock("@/lib/api/documents", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/documents")>()),
  ...documents,
}));
const api = vi.hoisted(() => ({
  listAnnotations: vi.fn(),
  createAnnotation: vi.fn(),
  updateAnnotation: vi.fn(),
  deleteAnnotation: vi.fn(),
}));
vi.mock("@/lib/api/annotations", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/annotations")>()),
  ...api,
}));

import { idleAnalysis, WebReaderNotesHarness } from "./reader-harness";
import { annotation } from "./annotation-fixtures";
import { selectText } from "./select-text";
import { AnnotationNotFoundError, AnnotationTooLongError } from "@/lib/api/annotations";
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
const segment = (i: number, text: string): SegmentRead => ({
  id: `s${i}`,
  segment_index: i,
  page_number: null,
  original_text: text,
  translation: null,
  start_offset: null,
  end_offset: null,
});
const progress = { loaded: true, initial: null, save: vi.fn() };

const SEGMENTS = [segment(0, "Intro."), segment(1, "😀 The river bank flows.")];
const marks = () => Array.from(document.querySelectorAll<HTMLElement>("mark[data-annotation-ids]"));

async function renderReader(
  stored: ReturnType<typeof annotation>[] = [],
  { analysis = idleAnalysis(), focusAnnotationId = null }: { analysis?: ReturnType<typeof idleAnalysis>; focusAnnotationId?: string | null } = {},
) {
  documents.listSegments.mockResolvedValue({ items: SEGMENTS, total: SEGMENTS.length });
  api.listAnnotations.mockResolvedValue(stored);
  render(<WebReaderNotesHarness document={doc} progress={progress} analysis={analysis} focusAnnotationId={focusAnnotationId} />);
  await screen.findByText("Intro.");
  await waitFor(() => expect(api.listAnnotations).toHaveBeenCalled());
  await act(async () => {});
  return analysis;
}

const paragraph = () => document.querySelector<HTMLElement>('[data-segment-id="s1"]')!;

beforeEach(() => {
  Object.values(api).forEach((fn) => fn.mockReset());
  documents.listSegments.mockReset();
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({ top: 0, bottom: 0, height: 100 } as DOMRect);
  vi.stubGlobal("scrollBy", vi.fn());
});
afterEach(() => {
  window.getSelection()?.removeAllRanges();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("저장한 하이라이트의 표시(문서를 다시 열었을 때)", () => {
  it("문서의 주석을 읽어 같은 위치에 색과 함께 칠한다(이모지 뒤의 글도 코드 포인트 → UTF-16으로 맞는다)", async () => {
    // "😀 The river bank flows."에서 river는 코드 포인트 6~11, UTF-16 7~12
    await renderReader([annotation({ id: "a1", segment_id: "s1", selected_text: "river", start_offset: 6, end_offset: 11, color: "GREEN" })]);

    expect(api.listAnnotations).toHaveBeenCalledWith("d1");
    expect(marks().map((m) => [m.textContent, m.dataset.annotationColor, m.dataset.annotationIds])).toEqual([["river", "GREEN", "a1"]]);
    // 칠해도 본문 글(선택 오프셋 계산의 기준)은 그대로다.
    expect(paragraph().textContent).toBe("😀 The river bank flows.");
  });

  it("겹치는 주석은 겹친 조각에 id를 모두 달고, 눌렀을 때 둘 다 편집할 수 있다", async () => {
    await renderReader([
      annotation({ id: "a1", selected_text: "The river", start_offset: 2, end_offset: 11, color: "YELLOW", created_at: "2026-12-13T09:00:00Z" }),
      annotation({ id: "a2", selected_text: "river bank", start_offset: 6, end_offset: 16, color: "BLUE", created_at: "2026-12-13T10:00:00Z" }),
    ]);

    expect(marks().map((m) => [m.textContent, m.dataset.annotationIds, m.dataset.annotationColor])).toEqual([
      ["The ", "a1", "YELLOW"],
      ["river", "a1 a2", "BLUE"],
      [" bank", "a2", "BLUE"],
    ]);

    await userEvent.setup().click(marks()[1]);

    const sheet = screen.getByRole("complementary", { name: "하이라이트·메모" });
    expect(within(sheet).getByRole("heading", { name: "겹친 하이라이트 2개" })).toBeTruthy();
    expect(within(sheet).getAllByRole("article")).toHaveLength(2);
  });

  it("세그먼트를 모르거나(segment_id null) 위치의 글이 선택 원문과 다른 주석은 칠하지 않고 화면도 깨지지 않는다", async () => {
    await renderReader([
      annotation({ id: "orphan", segment_id: null }),
      annotation({ id: "stale", selected_text: "stream", start_offset: 6, end_offset: 11 }),
      annotation({ id: "legacy", start_offset: null, end_offset: null }),
    ]);

    expect(marks()).toEqual([]);
    expect(paragraph().textContent).toBe("😀 The river bank flows.");
  });

  it("주석을 읽지 못해도 본문은 그대로 읽을 수 있다", async () => {
    documents.listSegments.mockResolvedValue({ items: SEGMENTS, total: 2 });
    api.listAnnotations.mockRejectedValue(new TypeError("Failed to fetch"));
    render(<WebReaderNotesHarness document={doc} progress={progress} />);

    expect(await screen.findByText("Intro.")).toBeTruthy();
    expect(marks()).toEqual([]);
  });
});

describe("선택 액션 바에서 하이라이트 저장", () => {
  it("색 이름 라벨이 붙은 4색 버튼과 메모 버튼이 분석 버튼과 함께 나오고, 누르기 전에는 저장하지 않는다", async () => {
    await renderReader();

    selectText(paragraph(), "river");

    const bar = await screen.findByRole("toolbar", { name: "선택 영역 작업" });
    const group = within(bar).getByRole("group", { name: "하이라이트와 메모" });
    expect(within(group).getAllByRole("button").map((b) => b.textContent)).toEqual(["노랑", "초록", "파랑", "분홍", "메모"]);
    expect(within(group).getByRole("button", { name: "노랑 하이라이트" })).toBeTruthy();
    expect(within(bar).getByRole("button", { name: "단어 분석" })).toBeTruthy();
    expect(api.createAnnotation).not.toHaveBeenCalled();
  });

  it("색을 누르면 세그먼트·선택 원문·코드 포인트 오프셋·색으로 저장하고, 바가 닫히며 그 자리에 칠한다", async () => {
    await renderReader();
    api.createAnnotation.mockResolvedValue(
      annotation({ id: "new", selected_text: "river", start_offset: 6, end_offset: 11, color: "GREEN" }),
    );
    selectText(paragraph(), "river");

    await userEvent.setup().click(await screen.findByRole("button", { name: "초록 하이라이트" }));

    expect(api.createAnnotation).toHaveBeenCalledWith(
      { document_id: "d1", segment_id: "s1", selected_text: "river", start_offset: 6, end_offset: 11 },
      { color: "GREEN" },
    );
    await waitFor(() => expect(marks().map((m) => [m.textContent, m.dataset.annotationColor])).toEqual([["river", "GREEN"]]));
    expect(screen.queryByRole("toolbar")).toBeNull();
    expect(window.getSelection()?.rangeCount).toBe(0);
  });

  it("저장하는 동안 색 버튼을 막고 안내를 보인다", async () => {
    await renderReader();
    let resolve!: (a: ReturnType<typeof annotation>) => void;
    api.createAnnotation.mockReturnValue(new Promise((r) => (resolve = r)));
    selectText(paragraph(), "river");

    await userEvent.setup().click(await screen.findByRole("button", { name: "노랑 하이라이트" }));

    expect(await screen.findByText("하이라이트를 저장하는 중입니다…")).toBeTruthy();
    expect((screen.getByRole("button", { name: "분홍 하이라이트" }) as HTMLButtonElement).disabled).toBe(true);
    await act(async () => resolve(annotation()));
  });

  it("413은 너무 길다고, 네트워크 오류는 연결 문구로 알리고, 바를 유지해 다시 누를 수 있다", async () => {
    await renderReader();
    api.createAnnotation.mockRejectedValueOnce(new AnnotationTooLongError(undefined)).mockRejectedValueOnce(new TypeError("Failed to fetch"));
    const user = userEvent.setup();
    selectText(paragraph(), "river");

    await user.click(await screen.findByRole("button", { name: "노랑 하이라이트" }));
    expect((await screen.findByRole("alert")).textContent).toContain("너무 깁니다");

    await user.click(screen.getByRole("button", { name: "노랑 하이라이트" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("네트워크"));
    expect(screen.getByRole("toolbar")).toBeTruthy();
    expect(marks()).toEqual([]);
  });

  it("저장하는 중에 다른 글을 고르면 새 바는 이전 요청의 상태 없이 열리고, 늦게 온 저장 결과도 목록에는 반영된다", async () => {
    await renderReader();
    let resolve!: (a: ReturnType<typeof annotation>) => void;
    api.createAnnotation.mockReturnValue(new Promise((r) => (resolve = r)));
    const user = userEvent.setup();
    selectText(paragraph(), "river");
    await user.click(await screen.findByRole("button", { name: "노랑 하이라이트" }));
    await screen.findByText("하이라이트를 저장하는 중입니다…");

    selectText(paragraph(), "bank");
    await waitFor(() => expect(screen.queryByText("하이라이트를 저장하는 중입니다…")).toBeNull());
    expect((screen.getByRole("button", { name: "노랑 하이라이트" }) as HTMLButtonElement).disabled).toBe(false);

    await act(async () => resolve(annotation({ id: "late", selected_text: "river", start_offset: 6, end_offset: 11 })));

    expect(marks().map((m) => m.textContent)).toEqual(["river"]);
    // 새 선택의 바는 그대로 남아 있다(옛 요청의 완료가 닫지 않는다).
    expect(screen.getByRole("toolbar")).toBeTruthy();
  });
});

describe("메모 입력", () => {
  it("'메모'를 누르면 분석 패널을 닫고 선택 글이 보이는 시트에서 입력해 Ctrl+Enter로 저장한다", async () => {
    const analysis = await renderReader();
    api.createAnnotation.mockResolvedValue(
      annotation({ id: "n1", annotation_type: "NOTE", selected_text: "river", start_offset: 6, end_offset: 11, color: "BLUE", note: "강 = 은유" }),
    );
    const user = userEvent.setup();
    selectText(paragraph(), "river");

    await user.click(await screen.findByRole("button", { name: "메모" }));

    expect(analysis.close).toHaveBeenCalled();
    expect(screen.queryByRole("toolbar")).toBeNull();
    const sheet = screen.getByRole("complementary", { name: "하이라이트·메모" });
    expect(within(sheet).getByText("river")).toBeTruthy();
    const textarea = within(sheet).getByRole("textbox", { name: "메모" });
    expect(document.activeElement).toBe(textarea);
    expect(api.createAnnotation).not.toHaveBeenCalled();

    await user.click(within(sheet).getByRole("radio", { name: "파랑" }));
    await user.type(textarea, "강 = 은유");
    await user.keyboard("{Control>}{Enter}{/Control}");

    expect(api.createAnnotation).toHaveBeenCalledWith(
      { document_id: "d1", segment_id: "s1", selected_text: "river", start_offset: 6, end_offset: 11 },
      { color: "BLUE", note: "강 = 은유" },
    );
    await waitFor(() => expect(screen.queryByRole("complementary", { name: "하이라이트·메모" })).toBeNull());
    expect(marks().map((m) => [m.textContent, m.dataset.annotationColor, m.dataset.noteEnd])).toEqual([["river", "BLUE", "true"]]);
  });

  it("비워 두고 저장하면 메모 없는 하이라이트(노랑)로 저장한다", async () => {
    await renderReader();
    api.createAnnotation.mockResolvedValue(annotation({ id: "n2" }));
    const user = userEvent.setup();
    selectText(paragraph(), "river");
    await user.click(await screen.findByRole("button", { name: "메모" }));

    await user.click(screen.getByRole("button", { name: "저장" }));

    expect(api.createAnnotation).toHaveBeenCalledWith(expect.objectContaining({ selected_text: "river" }), { color: "YELLOW", note: null });
  });

  it("저장에 실패하면 시트와 입력한 글을 지키고 코드별 문구를 보인다(404도 같은 방식)", async () => {
    await renderReader();
    api.createAnnotation.mockRejectedValueOnce(new AnnotationNotFoundError(undefined));
    const user = userEvent.setup();
    selectText(paragraph(), "river");
    await user.click(await screen.findByRole("button", { name: "메모" }));
    await user.type(screen.getByRole("textbox", { name: "메모" }), "잃으면 안 되는 글");

    await user.click(screen.getByRole("button", { name: "저장" }));

    expect((await screen.findByRole("alert")).textContent).toContain("찾을 수 없습니다");
    expect((screen.getByRole("textbox", { name: "메모" }) as HTMLTextAreaElement).value).toBe("잃으면 안 되는 글");
    expect((screen.getByRole("button", { name: "저장" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("취소하면 저장 없이 시트를 닫는다", async () => {
    await renderReader();
    const user = userEvent.setup();
    selectText(paragraph(), "river");
    await user.click(await screen.findByRole("button", { name: "메모" }));

    await user.click(screen.getByRole("button", { name: "취소" }));

    expect(screen.queryByRole("complementary", { name: "하이라이트·메모" })).toBeNull();
    expect(api.createAnnotation).not.toHaveBeenCalled();
  });

  it("분석 버튼을 누르면 열려 있던 메모 시트를 닫는다", async () => {
    const analysis = await renderReader([annotation({ id: "a1", selected_text: "river", start_offset: 6, end_offset: 11 })]);
    const user = userEvent.setup();
    await user.click(marks()[0]);
    expect(screen.getByRole("complementary", { name: "하이라이트·메모" })).toBeTruthy();

    selectText(paragraph(), "bank");
    await user.click(await screen.findByRole("button", { name: "단어 분석" }));

    expect(analysis.run).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("complementary", { name: "하이라이트·메모" })).toBeNull();
  });
});

describe("칠한 부분을 눌러 수정·삭제", () => {
  const stored = () => [
    annotation({ id: "a1", annotation_type: "NOTE", selected_text: "river", start_offset: 6, end_offset: 11, color: "YELLOW", note: "옛 메모" }),
  ];

  it("누르면 선택 원문·색·메모가 든 시트가 열리고, 키보드(Enter)로도 열린다", async () => {
    await renderReader(stored());
    const user = userEvent.setup();

    await user.click(marks()[0]);
    const sheet = screen.getByRole("complementary", { name: "하이라이트·메모" });
    expect(within(sheet).getByRole("textbox", { name: "메모" })).toHaveProperty("value", "옛 메모");
    expect(within(sheet).getByRole("radio", { name: "노랑" })).toHaveProperty("checked", true);
    expect(within(sheet).getByText("river")).toBeTruthy();

    await user.click(within(sheet).getByRole("button", { name: "하이라이트·메모 닫기" }));
    expect(screen.queryByRole("complementary", { name: "하이라이트·메모" })).toBeNull();

    marks()[0].focus();
    await user.keyboard("{Enter}");
    expect(screen.getByRole("complementary", { name: "하이라이트·메모" })).toBeTruthy();
  });

  it("색과 메모를 바꿔 저장하면 바뀐 필드만 PATCH하고 본문 색이 바뀐다", async () => {
    await renderReader(stored());
    api.updateAnnotation.mockResolvedValue({ ...stored()[0], color: "PINK", note: "새 메모" });
    const user = userEvent.setup();
    await user.click(marks()[0]);
    const sheet = screen.getByRole("complementary", { name: "하이라이트·메모" });

    await user.click(within(sheet).getByRole("radio", { name: "분홍" }));
    const textarea = within(sheet).getByRole("textbox", { name: "메모" });
    await user.clear(textarea);
    await user.type(textarea, "새 메모");
    await user.click(within(sheet).getByRole("button", { name: "저장" }));

    expect(api.updateAnnotation).toHaveBeenCalledWith("a1", { color: "PINK", note: "새 메모" });
    await waitFor(() => expect(marks()[0].dataset.annotationColor).toBe("PINK"));
    expect(screen.queryByRole("complementary", { name: "하이라이트·메모" })).toBeNull();
  });

  it("메모를 비우면 note를 null로 보내 지우고, 바꾼 것이 없으면 요청하지 않는다", async () => {
    await renderReader(stored());
    api.updateAnnotation.mockResolvedValue({ ...stored()[0], annotation_type: "HIGHLIGHT", note: null });
    const user = userEvent.setup();
    await user.click(marks()[0]);
    const sheet = screen.getByRole("complementary", { name: "하이라이트·메모" });

    await user.click(within(sheet).getByRole("button", { name: "저장" }));
    expect(api.updateAnnotation).not.toHaveBeenCalled();
    // 바뀐 것이 없으면 요청 없이 편집 폼이 닫힌다.
    expect(within(sheet).queryByRole("textbox", { name: "메모" })).toBeNull();

    await user.click(within(sheet).getByRole("button", { name: "수정" }));
    await user.clear(within(sheet).getByRole("textbox", { name: "메모" }));
    await user.click(within(sheet).getByRole("button", { name: "저장" }));
    expect(api.updateAnnotation).toHaveBeenCalledWith("a1", { note: null });
  });

  it("수정에 실패하면 문구를 보이고 입력을 지킨다(413)", async () => {
    await renderReader(stored());
    api.updateAnnotation.mockRejectedValue(new AnnotationTooLongError(undefined));
    const user = userEvent.setup();
    await user.click(marks()[0]);
    const sheet = screen.getByRole("complementary", { name: "하이라이트·메모" });
    await user.type(within(sheet).getByRole("textbox", { name: "메모" }), " 더");

    await user.click(within(sheet).getByRole("button", { name: "저장" }));

    expect((await within(sheet).findByRole("alert")).textContent).toContain("너무 깁니다");
    expect(within(sheet).getByRole("textbox", { name: "메모" })).toHaveProperty("value", "옛 메모 더");
  });

  it("삭제는 확인을 거쳐 DELETE하고, 칠해 둔 부분과 시트가 사라진다", async () => {
    await renderReader(stored());
    api.deleteAnnotation.mockResolvedValue(undefined);
    const user = userEvent.setup();
    await user.click(marks()[0]);
    const sheet = screen.getByRole("complementary", { name: "하이라이트·메모" });
    // 시트는 수정 중으로 열리므로 취소해 보기 모드로 돌아가 삭제 버튼을 쓴다.
    await user.click(within(sheet).getByRole("button", { name: "취소" }));

    await user.click(within(sheet).getByRole("button", { name: "삭제" }));
    expect(api.deleteAnnotation).not.toHaveBeenCalled();
    expect(within(sheet).getByRole("group", { name: "삭제 확인" }).textContent).toContain("되돌릴 수 없습니다");
    await user.click(within(within(sheet).getByRole("group", { name: "삭제 확인" })).getByRole("button", { name: "삭제" }));

    expect(api.deleteAnnotation).toHaveBeenCalledWith("a1");
    await waitFor(() => expect(marks()).toEqual([]));
    expect(screen.queryByRole("complementary", { name: "하이라이트·메모" })).toBeNull();
    expect(paragraph().textContent).toBe("😀 The river bank flows.");
  });

  it("이미 지워진(404) 주석을 지우면 오류 없이 목록에서 정리한다", async () => {
    await renderReader(stored());
    api.deleteAnnotation.mockRejectedValue(new AnnotationNotFoundError(undefined));
    const user = userEvent.setup();
    await user.click(marks()[0]);
    const sheet = screen.getByRole("complementary", { name: "하이라이트·메모" });
    await user.click(within(sheet).getByRole("button", { name: "취소" }));
    await user.click(within(sheet).getByRole("button", { name: "삭제" }));

    await user.click(within(within(sheet).getByRole("group", { name: "삭제 확인" })).getByRole("button", { name: "삭제" }));

    await waitFor(() => expect(marks()).toEqual([]));
  });
});

describe("메모 목록에서 넘어온 위치", () => {
  it("저장된 독서 위치 대신 그 주석으로 스크롤하고 표시를 강조한다", async () => {
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    await renderReader([annotation({ id: "a1", selected_text: "river", start_offset: 6, end_offset: 11 })], { focusAnnotationId: "a1" });

    expect(scrollIntoView).toHaveBeenCalledWith({ block: "center" });
    expect(scrollIntoView.mock.contexts[0]).toBe(marks()[0]);
    expect(marks()[0].dataset.focused).toBe("true");
    expect(window.scrollBy).not.toHaveBeenCalled();
    delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
  });
});

describe("독서 화면이 재사용될 때(캐시) 메모 목록에서 넘어온 위치", () => {
  const stored = () => [
    annotation({ id: "a1", selected_text: "river", start_offset: 6, end_offset: 11 }),
    annotation({ id: "a2", selected_text: "bank", start_offset: 12, end_offset: 16 }),
  ];
  /** 한 프레임 뒤 다시 맞추는 스크롤까지 지나가게 한다 */
  const nextFrame = () => act(() => new Promise<void>((resolve) => requestAnimationFrame(() => resolve())));
  const renderReusable = async (focusAnnotationId: string | null) => {
    documents.listSegments.mockResolvedValue({ items: SEGMENTS, total: SEGMENTS.length });
    api.listAnnotations.mockResolvedValue(stored());
    const view = render(<WebReaderNotesHarness document={doc} progress={progress} focusAnnotationId={focusAnnotationId} />);
    await screen.findByText("Intro.");
    await act(async () => {});
    const rerender = (id: string | null) =>
      view.rerender(<WebReaderNotesHarness document={doc} progress={progress} focusAnnotationId={id} />);
    return rerender;
  };

  it("이미 열려 있던 독서 화면에 다른 주석을 가리키는 값이 들어오면 그 주석으로 스크롤한다", async () => {
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    const rerender = await renderReusable(null);
    expect(scrollIntoView).not.toHaveBeenCalled();

    await act(async () => rerender("a2"));
    await nextFrame();

    expect(scrollIntoView).toHaveBeenCalled();
    expect(scrollIntoView.mock.contexts.every((target) => target === marks()[1])).toBe(true);
    scrollIntoView.mockClear();

    await act(async () => rerender("a1"));
    await nextFrame();

    expect(scrollIntoView).toHaveBeenCalled();
    expect(scrollIntoView.mock.contexts.every((target) => target === marks()[0])).toBe(true);
    delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
  });

  it("주석을 읽어 오는 동안 새 목록이 들어와도(저장 등) 이미 이동한 주석으로 다시 스크롤하지 않는다", async () => {
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    await renderReusable("a1");
    await nextFrame();
    const before = scrollIntoView.mock.calls.length;
    expect(before).toBeGreaterThan(0);
    api.createAnnotation.mockResolvedValue(annotation({ id: "new", selected_text: "bank", start_offset: 12, end_offset: 16, color: "GREEN" }));
    selectText(paragraph(), "flows");

    await userEvent.setup().click(await screen.findByRole("button", { name: "노랑 하이라이트" }));
    await waitFor(() => expect(api.createAnnotation).toHaveBeenCalled());
    await act(async () => {});
    await nextFrame();

    expect(scrollIntoView).toHaveBeenCalledTimes(before);
    delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
  });
});
