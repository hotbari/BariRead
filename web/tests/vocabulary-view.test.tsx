import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const listVocabulary = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api/vocabulary", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/vocabulary")>()),
  listVocabulary,
}));

import { VocabularyView } from "@/components/vocabulary/vocabulary-view";
import { word } from "./vocabulary-fixtures";

const page = (items: ReturnType<typeof word>[], total = items.length) => ({ items, total });

beforeEach(() => listVocabulary.mockReset());

describe("VocabularyView", () => {
  it("저장한 단어를 단어·품사·정의 한 줄·학습 상태·다음 복습일과 함께 보여 주고 상세로 연결한다", async () => {
    listVocabulary.mockResolvedValue(page([word(), word({ id: "v2", term: "transient", status: "LEARNING", part_of_speech: null })]));
    render(<VocabularyView />);

    const items = await screen.findAllByRole("link");
    expect(items).toHaveLength(2);
    expect(items[0].getAttribute("href")).toBe("/vocabulary/v1");
    const first = within(items[0]);
    expect(first.getByText("ephemeral")).toBeTruthy();
    expect(first.getByText("형용사")).toBeTruthy();
    expect(first.getByText("신규")).toBeTruthy();
    expect(first.getByText("lasting for a very short time")).toBeTruthy();
    expect(first.getByText(/다음 복습 2026\. 12\. 14\./)).toBeTruthy();
    expect(within(items[1]).getByText("학습 중")).toBeTruthy();
    expect(screen.getByText("저장한 단어 2개")).toBeTruthy();
    expect(listVocabulary).toHaveBeenCalledWith({ status: undefined, q: undefined, limit: 20 }, expect.anything());
  });

  it("학습 상태 필터를 누르면 그 상태로 다시 읽고, 누른 필터를 표시한다", async () => {
    listVocabulary.mockResolvedValue(page([word()]));
    render(<VocabularyView />);
    await screen.findByText("ephemeral");

    listVocabulary.mockResolvedValue(page([word({ id: "v3", term: "mastered-one", status: "MASTERED" })]));
    await userEvent.click(screen.getByRole("button", { name: "숙달" }));

    await screen.findByText("mastered-one");
    expect(listVocabulary).toHaveBeenLastCalledWith({ status: "MASTERED", q: undefined, limit: 20 }, expect.anything());
    expect(screen.getByRole("button", { name: "숙달" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "전체" }).getAttribute("aria-pressed")).toBe("false");
    expect(screen.getByText("조건에 맞는 단어 1개")).toBeTruthy();
  });

  it("검색어를 제출하면 앞뒤 공백을 지운 검색어로 다시 읽는다", async () => {
    listVocabulary.mockResolvedValue(page([word()]));
    render(<VocabularyView />);
    await screen.findByText("ephemeral");

    await userEvent.type(screen.getByRole("searchbox", { name: "단어 검색어" }), "  eph {Enter}");

    await waitFor(() => expect(listVocabulary).toHaveBeenLastCalledWith({ status: undefined, q: "eph", limit: 20 }, expect.anything()));
  });

  it("저장한 단어가 없으면 안내와 문서 링크를 보여 주고, 필터 결과가 없으면 조건을 바꾸라고 안내한다", async () => {
    listVocabulary.mockResolvedValue(page([]));
    render(<VocabularyView />);

    expect((await screen.findByRole("heading", { name: "저장한 단어가 없습니다" })).textContent).toBeTruthy();
    expect(screen.getByRole("link", { name: "문서 목록으로" }).getAttribute("href")).toBe("/documents");

    await userEvent.click(screen.getByRole("button", { name: "학습 중" }));
    expect(await screen.findByRole("heading", { name: "조건에 맞는 단어가 없습니다" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "문서 목록으로" })).toBeNull();
  });

  it("더 보기는 지금까지 받은 개수를 offset으로 다음 쪽을 이어 붙인다", async () => {
    listVocabulary.mockResolvedValueOnce(page([word()], 2));
    render(<VocabularyView />);
    await screen.findByText("ephemeral");

    listVocabulary.mockResolvedValueOnce(page([word({ id: "v2", term: "transient" })], 2));
    await userEvent.click(screen.getByRole("button", { name: "더 보기" }));

    await screen.findByText("transient");
    expect(listVocabulary).toHaveBeenLastCalledWith({ status: undefined, q: undefined, limit: 20, offset: 1 }, expect.anything());
    expect(screen.getAllByRole("link")).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "더 보기" })).toBeNull();
  });

  it("목록을 읽지 못하면 오류와 '다시 시도'를 보여 주고, 다시 시도하면 목록이 나온다", async () => {
    listVocabulary.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    render(<VocabularyView />);

    expect((await screen.findByRole("alert")).textContent).toContain("처리하지 못했습니다");
    listVocabulary.mockResolvedValueOnce(page([word()]));
    await userEvent.click(screen.getByRole("button", { name: "다시 시도" }));

    expect(await screen.findByText("ephemeral")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("긴 영어 단어는 줄바꿈되도록 overflow-wrap:anywhere를 쓴다", async () => {
    listVocabulary.mockResolvedValue(page([word({ term: "pneumonoultramicroscopicsilicovolcanoconiosis" })]));
    render(<VocabularyView />);

    expect((await screen.findByText("pneumonoultramicroscopicsilicovolcanoconiosis")).className).toContain("[overflow-wrap:anywhere]");
  });
});
