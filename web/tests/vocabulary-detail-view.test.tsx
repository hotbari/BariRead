import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const getVocabulary = vi.hoisted(() => vi.fn());
const deleteVocabulary = vi.hoisted(() => vi.fn());
const listDocuments = vi.hoisted(() => vi.fn());
const push = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api/vocabulary", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/vocabulary")>()),
  getVocabulary,
  deleteVocabulary,
}));
vi.mock("@/lib/api/documents", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/documents")>()),
  listDocuments,
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

import { VocabularyDetailView } from "@/components/vocabulary/vocabulary-detail-view";
import { ApiError } from "@/lib/api/client";
import { context, detail } from "./vocabulary-fixtures";

beforeEach(() => {
  getVocabulary.mockReset();
  deleteVocabulary.mockReset();
  push.mockReset();
  listDocuments.mockReset();
  listDocuments.mockResolvedValue([{ id: "d1", title: "On Brevity" }]);
});

describe("VocabularyDetailView", () => {
  it("PRD 2.5의 항목(사전적 의미·어원·관련 단어·예문·저장된 문맥·메모)과 AI 안내를 보여 준다", async () => {
    getVocabulary.mockResolvedValue(
      detail({
        contexts: [context(), context({ id: "c2", document_id: "d2", original_sentence: "Ephemeral again.", contextual_meaning: null })],
        context_count: 2,
      }),
    );
    render(<VocabularyDetailView vocabularyId="v1" />);

    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("ephemeral");
    expect(getVocabulary).toHaveBeenCalledWith("v1");
    expect(screen.getByText("AI가 생성한 설명입니다.", { exact: false })).toBeTruthy();
    expect(screen.getByText("lasting for a very short time")).toBeTruthy();
    expect(screen.getByText("그리스어 ephemeros에서 왔다.")).toBeTruthy();
    expect(screen.getByText("명사형", { exact: false })).toBeTruthy();
    expect(screen.getByText("Fame is ephemeral.")).toBeTruthy();
    expect(screen.getByText("Ephemeral data are discarded.")).toBeTruthy();
    expect(screen.getByText("시험에 자주 나옴")).toBeTruthy();
    expect(screen.getByText("저장된 문맥 (2)")).toBeTruthy();
    expect(screen.getByText("An ephemeral joy passed by.")).toBeTruthy();
    expect(screen.getByText("Ephemeral again.")).toBeTruthy();
    // 제목을 아는 문서는 제목으로, 모르는 문서는 "원문 문서"로 문서 링크를 건다.
    expect(screen.getByRole("link", { name: "On Brevity" }).getAttribute("href")).toBe("/documents/d1");
    expect(screen.getByRole("link", { name: "원문 문서" }).getAttribute("href")).toBe("/documents/d2");
    // 출처 문서 링크는 터치 영역 44px 이상이다.
    expect(screen.getByRole("link", { name: "On Brevity" }).className).toContain("min-h-11");
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("어원이 불확실하면 '불확실' 표시와 경고를 보여 준다", async () => {
    getVocabulary.mockResolvedValue(detail({ etymology_uncertain: true }));
    render(<VocabularyDetailView vocabularyId="v1" />);

    const note = await screen.findByRole("note");
    expect(note.textContent).toContain("불확실");
    expect(note.textContent).toContain("확신하지 못했습니다");
  });

  it("문서 제목을 읽지 못해도 상세는 그대로 보인다", async () => {
    listDocuments.mockRejectedValue(new TypeError("Failed to fetch"));
    getVocabulary.mockResolvedValue(detail());
    render(<VocabularyDetailView vocabularyId="v1" />);

    expect(await screen.findByRole("link", { name: "원문 문서" })).toBeTruthy();
  });

  it("삭제는 확인 문구를 거친 뒤 DELETE를 보내고 단어장으로 돌아간다", async () => {
    getVocabulary.mockResolvedValue(detail());
    deleteVocabulary.mockResolvedValue(undefined);
    render(<VocabularyDetailView vocabularyId="v1" />);

    await userEvent.click(await screen.findByRole("button", { name: "단어 삭제" }));
    const confirm = screen.getByRole("group", { name: "삭제 확인" });
    expect(confirm.textContent).toContain("저장된 문맥 1개");
    expect(deleteVocabulary).not.toHaveBeenCalled();

    await userEvent.click(within(confirm).getByRole("button", { name: "삭제" }));

    expect(deleteVocabulary).toHaveBeenCalledWith("v1");
    expect(push).toHaveBeenCalledWith("/vocabulary");
  });

  it("확인 중 '취소'를 누르면 삭제하지 않는다", async () => {
    getVocabulary.mockResolvedValue(detail());
    render(<VocabularyDetailView vocabularyId="v1" />);

    await userEvent.click(await screen.findByRole("button", { name: "단어 삭제" }));
    await userEvent.click(screen.getByRole("button", { name: "취소" }));

    expect(deleteVocabulary).not.toHaveBeenCalled();
    expect(screen.queryByRole("group", { name: "삭제 확인" })).toBeNull();
  });

  it("삭제가 실패하면 오류를 알리고 단어장으로 이동하지 않는다", async () => {
    getVocabulary.mockResolvedValue(detail());
    deleteVocabulary.mockRejectedValue(new TypeError("Failed to fetch"));
    render(<VocabularyDetailView vocabularyId="v1" />);

    await userEvent.click(await screen.findByRole("button", { name: "단어 삭제" }));
    await userEvent.click(screen.getByRole("button", { name: "삭제" }));

    expect((await screen.findByRole("alert")).textContent).toContain("처리하지 못했습니다");
    expect(push).not.toHaveBeenCalled();
  });

  it("없는 단어(404)는 이미 삭제됐다고 알린다", async () => {
    getVocabulary.mockRejectedValue(new ApiError(404, "x"));
    render(<VocabularyDetailView vocabularyId="gone" />);

    expect((await screen.findByRole("alert")).textContent).toContain("이미 삭제되었거나");
    expect(screen.getByRole("link", { name: "단어장" }).getAttribute("href")).toBe("/vocabulary");
  });
});
