import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const documents = vi.hoisted(() => ({ getDocument: vi.fn() }));
vi.mock("@/lib/api/documents", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/documents")>()),
  ...documents,
}));
const api = vi.hoisted(() => ({
  listAnnotations: vi.fn(),
  updateAnnotation: vi.fn(),
  deleteAnnotation: vi.fn(),
}));
vi.mock("@/lib/api/annotations", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/annotations")>()),
  ...api,
}));

import { NotesView } from "@/components/notes/notes-view";
import { annotation } from "./annotation-fixtures";
import { AnnotationTooLongError } from "@/lib/api/annotations";
import { ApiError } from "@/lib/api/client";
import type { DocumentRead } from "@/lib/api/documents";

const doc: DocumentRead = {
  id: "d1",
  title: "On Brevity",
  author: null,
  source_url: null,
  document_type: "WEB",
  source_language: "en",
  status: "READY",
  created_at: "2026-12-01T09:00:00Z",
};

const stored = () => [
  annotation({ id: "a1", selected_text: "river", color: "GREEN", note: null }),
  annotation({ id: "a2", annotation_type: "NOTE", selected_text: "bank", start_offset: 10, end_offset: 14, color: "PINK", note: "은행 아님\n둑" }),
  annotation({ id: "a3", segment_id: null, annotation_type: "NOTE", selected_text: "orphaned sentence", color: "BLUE", note: "재처리 전 메모" }),
];

beforeEach(() => {
  Object.values(api).forEach((fn) => fn.mockReset());
  documents.getDocument.mockReset();
  documents.getDocument.mockResolvedValue(doc);
  api.listAnnotations.mockResolvedValue(stored());
});

describe("NotesView", () => {
  it("문서의 하이라이트·메모를 서버가 준 읽는 순서대로, 색 이름·선택 원문·메모와 함께 보여 준다", async () => {
    render(<NotesView documentId="d1" />);

    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("하이라이트·메모");
    expect(screen.getByText("On Brevity")).toBeTruthy();
    expect(api.listAnnotations).toHaveBeenCalledWith("d1");
    expect(screen.getByText("3개")).toBeTruthy();
    const cards = screen.getAllByRole("article");
    expect(cards.map((card) => card.getAttribute("aria-label"))).toEqual(["초록 하이라이트", "분홍 메모", "파랑 메모"]);
    expect(within(cards[0]).getByText("river")).toBeTruthy();
    expect(within(cards[0]).getByText("메모가 없습니다.")).toBeTruthy();
    expect(within(cards[1]).getByText(/은행 아님/).textContent).toBe("은행 아님\n둑");
  });

  it("항목의 '원문 위치로 이동'은 독서 화면의 그 주석 위치로 가는 링크이고 터치 영역이 44px 이상이다", async () => {
    render(<NotesView documentId="d1" />);
    await screen.findByText("3개");

    const links = screen.getAllByRole("link", { name: "원문 위치로 이동" });

    expect(links.map((link) => link.getAttribute("href"))).toEqual(["/documents/d1?annotation=a1", "/documents/d1?annotation=a2"]);
    expect(links[0].className).toContain("min-h-11");
    expect(screen.getByRole("link", { name: "문서 읽기" }).getAttribute("href")).toBe("/documents/d1");
  });

  it("세그먼트를 잃은(segment_id null) 항목은 목록에 남기고 위치 이동 대신 '원문 위치를 찾을 수 없음'으로 안내한다", async () => {
    render(<NotesView documentId="d1" />);
    await screen.findByText("3개");

    const orphan = screen.getByRole("article", { name: "파랑 메모" });

    expect(within(orphan).getByText("orphaned sentence")).toBeTruthy();
    expect(within(orphan).getByText("재처리 전 메모")).toBeTruthy();
    expect(within(orphan).getByText("원문 위치를 찾을 수 없음")).toBeTruthy();
    expect(within(orphan).queryByRole("link")).toBeNull();
    // 이 항목도 수정·삭제할 수 있다.
    expect(within(orphan).getByRole("button", { name: "수정" })).toBeTruthy();
    expect(within(orphan).getByRole("button", { name: "삭제" })).toBeTruthy();
  });

  it("선택 원문이 비어 있는 옛 기록도 화면이 깨지지 않는다", async () => {
    api.listAnnotations.mockResolvedValue([annotation({ id: "legacy", segment_id: null, selected_text: null, start_offset: null, end_offset: null, color: null })]);
    render(<NotesView documentId="d1" />);

    expect(await screen.findByText("선택한 글이 기록되어 있지 않습니다.")).toBeTruthy();
    expect(screen.getByRole("article", { name: "노랑 하이라이트" })).toBeTruthy();
  });

  it("긴 영어 단어·문장이 줄바꿈되도록 선택 원문과 메모에 overflow-wrap 클래스를 둔다", async () => {
    render(<NotesView documentId="d1" />);
    await screen.findByText("3개");

    expect(screen.getByText("river").className).toContain("[overflow-wrap:anywhere]");
    expect(screen.getByText(/은행 아님/).className).toContain("[overflow-wrap:anywhere]");
  });

  it("주석이 없으면 빈 상태 안내와 독서 화면 링크를 보인다", async () => {
    api.listAnnotations.mockResolvedValue([]);
    render(<NotesView documentId="d1" />);

    expect(await screen.findByText("아직 하이라이트나 메모가 없습니다.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "문서 읽으러 가기" }).getAttribute("href")).toBe("/documents/d1");
    expect(screen.queryByRole("article")).toBeNull();
  });

  it("메모를 수정하면 PATCH하고 목록에 바로 반영하며, 비우면 null로 지운다", async () => {
    api.updateAnnotation.mockResolvedValueOnce({ ...stored()[1], note: "둑 = 강둑", color: "BLUE" });
    const user = userEvent.setup();
    render(<NotesView documentId="d1" />);
    await screen.findByText("3개");
    const card = screen.getByRole("article", { name: "분홍 메모" });

    await user.click(within(card).getByRole("button", { name: "수정" }));
    await user.click(within(card).getByRole("radio", { name: "파랑" }));
    const textarea = within(card).getByRole("textbox", { name: "메모" });
    await user.clear(textarea);
    await user.type(textarea, "둑 = 강둑");
    await user.click(within(card).getByRole("button", { name: "저장" }));

    expect(api.updateAnnotation).toHaveBeenCalledWith("a2", { color: "BLUE", note: "둑 = 강둑" });
    await waitFor(() => expect(screen.getAllByRole("article").map((c) => c.getAttribute("aria-label"))).toEqual(["초록 하이라이트", "파랑 메모", "파랑 메모"]));
    expect(screen.getByText("둑 = 강둑")).toBeTruthy();
  });

  it("메모를 비워 저장하면 note를 null로 보낸다", async () => {
    api.updateAnnotation.mockResolvedValueOnce({ ...stored()[1], annotation_type: "HIGHLIGHT", note: null });
    const user = userEvent.setup();
    render(<NotesView documentId="d1" />);
    await screen.findByText("3개");
    const card = screen.getByRole("article", { name: "분홍 메모" });

    await user.click(within(card).getByRole("button", { name: "수정" }));
    await user.clear(within(card).getByRole("textbox", { name: "메모" }));
    await user.click(within(card).getByRole("button", { name: "저장" }));

    expect(api.updateAnnotation).toHaveBeenCalledWith("a2", { note: null });
    await screen.findByRole("article", { name: "분홍 하이라이트" });
  });

  it("수정 저장이 413으로 실패하면 문구를 보이고 입력을 유지한다", async () => {
    api.updateAnnotation.mockRejectedValue(new AnnotationTooLongError(undefined));
    const user = userEvent.setup();
    render(<NotesView documentId="d1" />);
    await screen.findByText("3개");
    const card = screen.getByRole("article", { name: "분홍 메모" });

    await user.click(within(card).getByRole("button", { name: "수정" }));
    await user.type(within(card).getByRole("textbox", { name: "메모" }), " 추가");
    await user.click(within(card).getByRole("button", { name: "저장" }));

    expect((await within(card).findByRole("alert")).textContent).toContain("너무 깁니다");
    expect(within(card).getByRole("textbox", { name: "메모" })).toHaveProperty("value", "은행 아님\n둑 추가");
  });

  it("삭제는 확인 문구를 거쳐 DELETE하고 항목이 사라진다. 취소하면 아무 일도 없다", async () => {
    api.deleteAnnotation.mockResolvedValue(undefined);
    const user = userEvent.setup();
    render(<NotesView documentId="d1" />);
    await screen.findByText("3개");
    const card = screen.getByRole("article", { name: "분홍 메모" });

    await user.click(within(card).getByRole("button", { name: "삭제" }));
    expect(within(card).getByRole("group", { name: "삭제 확인" }).textContent).toContain("메모와 하이라이트를 삭제할까요?");
    await user.click(within(card).getByRole("button", { name: "취소" }));
    expect(api.deleteAnnotation).not.toHaveBeenCalled();

    await user.click(within(card).getByRole("button", { name: "삭제" }));
    await user.click(within(within(card).getByRole("group", { name: "삭제 확인" })).getByRole("button", { name: "삭제" }));

    expect(api.deleteAnnotation).toHaveBeenCalledWith("a2");
    await waitFor(() => expect(screen.queryByRole("article", { name: "분홍 메모" })).toBeNull());
    expect(screen.getByText("2개")).toBeTruthy();
  });

  it("삭제가 서버 오류로 실패하면 항목을 지우지 않고 알린다", async () => {
    api.deleteAnnotation.mockRejectedValue(new ApiError(500, "x"));
    const user = userEvent.setup();
    render(<NotesView documentId="d1" />);
    await screen.findByText("3개");
    const card = screen.getByRole("article", { name: "분홍 메모" });

    await user.click(within(card).getByRole("button", { name: "삭제" }));
    await user.click(within(within(card).getByRole("group", { name: "삭제 확인" })).getByRole("button", { name: "삭제" }));

    expect((await within(card).findByRole("alert")).textContent).toContain("처리하지 못했습니다");
    expect(screen.getByText("3개")).toBeTruthy();
  });

  it("목록을 읽지 못하면 알리고 다시 시도하면 읽어 온다", async () => {
    api.listAnnotations.mockRejectedValueOnce(new ApiError(500, "x"));
    const user = userEvent.setup();
    render(<NotesView documentId="d1" />);

    expect((await screen.findByRole("alert")).textContent).toContain("불러오지 못했습니다");

    await user.click(screen.getByRole("button", { name: "다시 시도" }));

    expect(await screen.findByText("3개")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("없는 문서(404)와 문서 불러오기 실패를 구분해 안내한다", async () => {
    documents.getDocument.mockRejectedValueOnce(new ApiError(404, "x"));
    const missing = render(<NotesView documentId="nope" />);
    expect((await screen.findByRole("alert")).textContent).toContain("문서를 찾을 수 없습니다");
    expect(screen.getByRole("link", { name: "문서 목록" }).getAttribute("href")).toBe("/documents");
    missing.unmount();

    documents.getDocument.mockRejectedValueOnce(new ApiError(500, "x"));
    render(<NotesView documentId="d1" />);
    expect((await screen.findByRole("alert")).textContent).toContain("문서를 불러오지 못했습니다");
  });
});
