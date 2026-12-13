import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const getVocabulary = vi.hoisted(() => vi.fn());
const deleteVocabulary = vi.hoisted(() => vi.fn());
const updateVocabularyNote = vi.hoisted(() => vi.fn());
const deleteVocabularyContext = vi.hoisted(() => vi.fn());
const listDocuments = vi.hoisted(() => vi.fn());
const push = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api/vocabulary", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/vocabulary")>()),
  getVocabulary,
  deleteVocabulary,
  updateVocabularyNote,
  deleteVocabularyContext,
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
  updateVocabularyNote.mockReset();
  deleteVocabularyContext.mockReset();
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

  describe("메모 수정", () => {
    it("저장을 누를 때만 PATCH하고, 서버가 돌려준 단어로 메모를 갱신한다", async () => {
      getVocabulary.mockResolvedValue(detail());
      updateVocabularyNote.mockResolvedValue(detail({ note: "새 메모\n둘째 줄" }));
      const user = userEvent.setup();
      render(<VocabularyDetailView vocabularyId="v1" />);

      await user.click(await screen.findByRole("button", { name: "메모 수정" }));
      const textarea = screen.getByRole("textbox", { name: "단어 메모" });
      expect(textarea).toHaveProperty("value", "시험에 자주 나옴");
      expect(document.activeElement).toBe(textarea);
      await user.clear(textarea);
      await user.type(textarea, "새 메모");
      expect(updateVocabularyNote).not.toHaveBeenCalled();
      await user.keyboard("{Control>}{Enter}{/Control}");

      expect(updateVocabularyNote).toHaveBeenCalledWith("v1", "새 메모");
      expect(await screen.findByText(/새 메모/)).toBeTruthy();
      expect(screen.queryByRole("textbox")).toBeNull();
      expect(screen.getByRole("button", { name: "메모 수정" })).toBeTruthy();
    });

    it("메모를 비워 저장하면 null로 보내 메모를 지운다", async () => {
      getVocabulary.mockResolvedValue(detail());
      updateVocabularyNote.mockResolvedValue(detail({ note: null }));
      const user = userEvent.setup();
      render(<VocabularyDetailView vocabularyId="v1" />);

      await user.click(await screen.findByRole("button", { name: "메모 수정" }));
      await user.clear(screen.getByRole("textbox", { name: "단어 메모" }));
      await user.click(screen.getByRole("button", { name: "저장" }));

      expect(updateVocabularyNote).toHaveBeenCalledWith("v1", null);
      expect(await screen.findByText("메모가 없습니다.")).toBeTruthy();
      expect(screen.getByRole("button", { name: "메모 쓰기" })).toBeTruthy();
    });

    it("취소하면 저장 없이 원래 메모로 돌아가고, 다시 열면 원래 메모로 시작한다", async () => {
      getVocabulary.mockResolvedValue(detail());
      const user = userEvent.setup();
      render(<VocabularyDetailView vocabularyId="v1" />);

      await user.click(await screen.findByRole("button", { name: "메모 수정" }));
      await user.type(screen.getByRole("textbox", { name: "단어 메모" }), " 추가");
      await user.click(screen.getByRole("button", { name: "취소" }));

      expect(updateVocabularyNote).not.toHaveBeenCalled();
      expect(screen.getByText("시험에 자주 나옴")).toBeTruthy();
      await user.click(screen.getByRole("button", { name: "메모 수정" }));
      expect(screen.getByRole("textbox", { name: "단어 메모" })).toHaveProperty("value", "시험에 자주 나옴");
    });

    it("413이면 너무 길다고 알리고 입력을 유지하며, 네트워크 오류도 알린다", async () => {
      getVocabulary.mockResolvedValue(detail());
      updateVocabularyNote.mockRejectedValueOnce(new ApiError(413, "x")).mockRejectedValueOnce(new TypeError("Failed to fetch"));
      const user = userEvent.setup();
      render(<VocabularyDetailView vocabularyId="v1" />);
      await user.click(await screen.findByRole("button", { name: "메모 수정" }));
      await user.type(screen.getByRole("textbox", { name: "단어 메모" }), " 길게");

      await user.click(screen.getByRole("button", { name: "저장" }));
      expect((await screen.findByRole("alert")).textContent).toContain("메모가 너무 깁니다");
      expect(screen.getByRole("textbox", { name: "단어 메모" })).toHaveProperty("value", "시험에 자주 나옴 길게");

      await user.click(screen.getByRole("button", { name: "저장" }));
      await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("처리하지 못했습니다"));
    });

    it("이미 지워진 단어(404)에 저장하면 그렇다고 알린다", async () => {
      getVocabulary.mockResolvedValue(detail());
      updateVocabularyNote.mockRejectedValue(new ApiError(404, "x"));
      const user = userEvent.setup();
      render(<VocabularyDetailView vocabularyId="v1" />);

      await user.click(await screen.findByRole("button", { name: "메모 수정" }));
      await user.click(screen.getByRole("button", { name: "저장" }));

      expect((await screen.findByRole("alert")).textContent).toContain("이미 삭제되었거나");
    });
  });

  describe("문맥 삭제", () => {
    const twoContexts = () =>
      detail({
        contexts: [context(), context({ id: "c2", original_sentence: "Ephemeral again.", contextual_meaning: null })],
        context_count: 2,
      });

    it("확인을 거쳐 그 문맥 하나만 DELETE하고 화면에서 뺀다(단어는 남는다)", async () => {
      getVocabulary.mockResolvedValue(twoContexts());
      deleteVocabularyContext.mockResolvedValue(undefined);
      const user = userEvent.setup();
      render(<VocabularyDetailView vocabularyId="v1" />);
      await screen.findByText("저장된 문맥 (2)");

      await user.click(screen.getAllByRole("button", { name: "문맥 삭제" })[1]);
      const confirm = screen.getByRole("group", { name: "문맥 삭제 확인" });
      expect(confirm.textContent).toContain("단어와 설명, 복습 기록은 그대로 남습니다");
      expect(confirm.textContent).not.toContain("마지막 문맥");
      expect(deleteVocabularyContext).not.toHaveBeenCalled();
      await user.click(within(confirm).getByRole("button", { name: "문맥 삭제" }));

      expect(deleteVocabularyContext).toHaveBeenCalledWith("v1", "c2");
      expect(await screen.findByText("저장된 문맥 (1)")).toBeTruthy();
      expect(screen.queryByText("Ephemeral again.")).toBeNull();
      expect(screen.getByText("An ephemeral joy passed by.")).toBeTruthy();
      expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("ephemeral");
    });

    it("마지막 문맥은 단어가 남는다는 안내를 보이고, 지운 뒤에도 단어와 문맥 없음 안내가 남는다", async () => {
      getVocabulary.mockResolvedValue(detail());
      deleteVocabularyContext.mockResolvedValue(undefined);
      const user = userEvent.setup();
      render(<VocabularyDetailView vocabularyId="v1" />);

      await user.click(await screen.findByRole("button", { name: "문맥 삭제" }));
      const confirm = screen.getByRole("group", { name: "문맥 삭제 확인" });
      expect(confirm.textContent).toContain("마지막 문맥이어도 단어는 단어장에 남습니다");
      await user.click(within(confirm).getByRole("button", { name: "문맥 삭제" }));

      expect(await screen.findByText("저장된 문맥 (0)")).toBeTruthy();
      expect(screen.getByText(/저장된 문맥이 없습니다/)).toBeTruthy();
      expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("ephemeral");
      expect(screen.getByText("lasting for a very short time")).toBeTruthy();
      expect(push).not.toHaveBeenCalled();
    });

    it("취소하면 삭제하지 않고, 실패하면 오류를 알리고 문맥을 남긴다", async () => {
      getVocabulary.mockResolvedValue(twoContexts());
      deleteVocabularyContext.mockRejectedValue(new ApiError(500, "x"));
      const user = userEvent.setup();
      render(<VocabularyDetailView vocabularyId="v1" />);
      await screen.findByText("저장된 문맥 (2)");

      await user.click(screen.getAllByRole("button", { name: "문맥 삭제" })[0]);
      await user.click(screen.getByRole("button", { name: "취소" }));
      expect(deleteVocabularyContext).not.toHaveBeenCalled();

      await user.click(screen.getAllByRole("button", { name: "문맥 삭제" })[0]);
      await user.click(within(screen.getByRole("group", { name: "문맥 삭제 확인" })).getByRole("button", { name: "문맥 삭제" }));

      expect((await screen.findByRole("alert")).textContent).toContain("처리하지 못했습니다");
      expect(screen.getByText("저장된 문맥 (2)")).toBeTruthy();
    });

    it("이미 지워진(404) 문맥을 지우면 오류 없이 화면에서 뺀다", async () => {
      getVocabulary.mockResolvedValue(twoContexts());
      deleteVocabularyContext.mockRejectedValue(new ApiError(404, "x"));
      const user = userEvent.setup();
      render(<VocabularyDetailView vocabularyId="v1" />);
      await screen.findByText("저장된 문맥 (2)");

      await user.click(screen.getAllByRole("button", { name: "문맥 삭제" })[1]);
      await user.click(within(screen.getByRole("group", { name: "문맥 삭제 확인" })).getByRole("button", { name: "문맥 삭제" }));

      expect(await screen.findByText("저장된 문맥 (1)")).toBeTruthy();
      expect(screen.queryByText("Ephemeral again.")).toBeNull();
    });

    it("문맥 삭제 버튼과 메모 버튼의 터치 영역은 44px 이상이다", async () => {
      getVocabulary.mockResolvedValue(detail());
      render(<VocabularyDetailView vocabularyId="v1" />);

      expect((await screen.findByRole("button", { name: "문맥 삭제" })).className).toContain("h-11");
      expect(screen.getByRole("button", { name: "메모 수정" }).className).toContain("h-11");
    });
  });
});
