import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const getTodayReviews = vi.hoisted(() => vi.fn());
const recordReview = vi.hoisted(() => vi.fn());
const listDocuments = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api/reviews", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/reviews")>()),
  getTodayReviews,
  recordReview,
}));
vi.mock("@/lib/api/documents", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/documents")>()),
  listDocuments,
}));

import { ReviewView } from "@/components/review/review-view";
import { ReviewNotDueError, ReviewWordMissingError } from "@/lib/api/reviews";
import { ApiError } from "@/lib/api/client";
import { context, detail } from "./vocabulary-fixtures";

const cards = () => [
  detail(),
  detail({ id: "v2", term: "transient", contexts: [context({ id: "c2", original_sentence: "A transient visitor.", contextual_meaning: "일시적인" })] }),
];
const queue = (items = cards(), total_due = items.length) => ({ items, total_due, limit: 20 });

beforeEach(() => {
  getTodayReviews.mockReset();
  recordReview.mockReset();
  listDocuments.mockReset();
  listDocuments.mockResolvedValue([{ id: "d1", title: "On Brevity" }]);
  getTodayReviews.mockResolvedValue(queue());
  recordReview.mockResolvedValue({ review: {}, vocabulary: {} });
});

const reveal = () => userEvent.click(screen.getByRole("button", { name: "답 보기" }));
const rate = (name: string) => userEvent.click(screen.getByRole("button", { name }));

describe("ReviewView 카드 흐름", () => {
  it("앞면에는 단어와 원문 문장 일부·진행만 보이고 뜻과 평가 버튼은 숨긴다", async () => {
    render(<ReviewView />);

    expect(await screen.findByText("ephemeral")).toBeTruthy();
    expect(screen.getByText("An ephemeral joy passed by.")).toBeTruthy();
    expect(screen.getByText("1 / 2")).toBeTruthy();
    expect(screen.queryByText("lasting for a very short time")).toBeNull();
    expect(screen.queryByRole("group", { name: "기억 평가" })).toBeNull();
  });

  it("'답 보기'로 뒷면(의미·예문·문맥)을 열고 다시·어려움·보통·쉬움을 고르게 한다", async () => {
    render(<ReviewView />);
    await screen.findByText("ephemeral");

    await reveal();

    expect(screen.getByText("lasting for a very short time")).toBeTruthy();
    expect(screen.getByText("Fame is ephemeral.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "On Brevity" }).getAttribute("href")).toBe("/documents/d1");
    expect(screen.getByText("AI가 생성한 설명입니다.", { exact: false })).toBeTruthy();
    const group = screen.getByRole("group", { name: "기억 평가" });
    expect(within(group).getAllByRole("button").map((b) => b.textContent)).toEqual(["다시1", "어려움2", "보통3", "쉬움4"]);
    expect(screen.queryByRole("button", { name: "답 보기" })).toBeNull();
  });

  it("평가하면 결과를 저장하고 다음 카드의 앞면으로 넘어가며, 끝나면 완료 안내와 단어장 링크를 보여 준다", async () => {
    render(<ReviewView />);
    await screen.findByText("ephemeral");

    await reveal();
    await rate("보통");
    expect(recordReview).toHaveBeenCalledWith("v1", "GOOD");
    expect(await screen.findByText("transient")).toBeTruthy();
    expect(screen.getByText("2 / 2")).toBeTruthy();
    expect(screen.queryByRole("group", { name: "기억 평가" })).toBeNull();

    await reveal();
    await rate("쉬움");
    expect(recordReview).toHaveBeenLastCalledWith("v2", "EASY");

    expect(await screen.findByRole("heading", { name: "오늘의 복습을 마쳤습니다" })).toBeTruthy();
    expect(screen.getByText("단어 2개의 복습 결과를 저장했습니다.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "단어장으로" }).getAttribute("href")).toBe("/vocabulary");
  });

  it("평가 요청 중에는 버튼이 비활성이고 같은 카드의 평가를 두 번 보내지 않는다", async () => {
    let resolve!: (value: unknown) => void;
    recordReview.mockReturnValue(new Promise((r) => (resolve = r)));
    render(<ReviewView />);
    await screen.findByText("ephemeral");
    await reveal();

    await rate("쉬움");
    for (const button of within(screen.getByRole("group", { name: "기억 평가" })).getAllByRole("button")) {
      expect((button as HTMLButtonElement).disabled).toBe(true);
    }
    await userEvent.click(screen.getByRole("button", { name: "어려움" }));
    await userEvent.keyboard("1");
    expect(recordReview).toHaveBeenCalledTimes(1);

    await act(async () => resolve({ review: {}, vocabulary: {} }));
    expect(await screen.findByText("transient")).toBeTruthy();
  });

  it("409(이미 복습한 카드)는 평가 없이 다음 카드로 넘어가며 안내하고, 저장한 수에 세지 않는다", async () => {
    recordReview.mockRejectedValueOnce(new ReviewNotDueError(undefined));
    render(<ReviewView />);
    await screen.findByText("ephemeral");
    await reveal();
    await rate("보통");

    expect(await screen.findByText("transient")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe("이미 복습한 카드입니다. 다음 카드로 넘어갑니다.");

    await reveal();
    await rate("보통");
    expect(await screen.findByText("단어 1개의 복습 결과를 저장했습니다.")).toBeTruthy();
  });

  it("삭제된 단어(404)도 다음 카드로 넘어간다", async () => {
    recordReview.mockRejectedValueOnce(new ReviewWordMissingError(undefined));
    render(<ReviewView />);
    await screen.findByText("ephemeral");
    await reveal();
    await rate("다시");

    expect(await screen.findByText("transient")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("삭제된 단어");
  });

  it("저장하지 못하면 같은 카드에 머물며 알리고, 다시 고르면 저장한다", async () => {
    recordReview.mockRejectedValueOnce(new ApiError(500, "x"));
    render(<ReviewView />);
    await screen.findByText("ephemeral");
    await reveal();
    await rate("어려움");

    expect((await screen.findByRole("alert")).textContent).toContain("저장하지 못했습니다");
    expect(screen.getByText("1 / 2")).toBeTruthy();
    await rate("어려움");

    expect(recordReview).toHaveBeenCalledTimes(2);
    expect(await screen.findByText("transient")).toBeTruthy();
  });

  it("답을 연 뒤에는 키보드 1~4로 평가하고, 답을 열기 전의 숫자 키는 무시한다", async () => {
    render(<ReviewView />);
    await screen.findByText("ephemeral");

    await userEvent.keyboard("3");
    expect(recordReview).not.toHaveBeenCalled();

    await reveal();
    await userEvent.keyboard("1");
    expect(recordReview).toHaveBeenCalledWith("v1", "AGAIN");
    await screen.findByText("transient");

    await reveal();
    await userEvent.keyboard("4");
    expect(recordReview).toHaveBeenLastCalledWith("v2", "EASY");
  });

  it("평가 버튼과 '답 보기'는 터치 영역이 44px 이상이다(h-12 = 48px)", async () => {
    render(<ReviewView />);
    await screen.findByText("ephemeral");
    expect(screen.getByRole("button", { name: "답 보기" }).className).toContain("h-12");
    await reveal();
    for (const button of within(screen.getByRole("group", { name: "기억 평가" })).getAllByRole("button")) {
      expect(button.className).toContain("h-12");
    }
  });
});

describe("ReviewView 빈 상태·오류·이어서 복습", () => {
  it("복습할 단어가 없으면 빈 상태를 보여 준다", async () => {
    getTodayReviews.mockResolvedValue(queue([]));
    render(<ReviewView />);

    expect(await screen.findByRole("heading", { name: "오늘 복습할 단어가 없습니다" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "단어장으로" })).toBeTruthy();
  });

  it("목록을 읽지 못하면 오류를 알리고 '다시 시도'로 다시 읽는다", async () => {
    getTodayReviews.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    render(<ReviewView />);

    expect((await screen.findByRole("alert")).textContent).toContain("불러오지 못했습니다");
    await userEvent.click(screen.getByRole("button", { name: "다시 시도" }));
    expect(await screen.findByText("ephemeral")).toBeTruthy();
  });

  it("한 번에 돌려주는 수보다 복습할 단어가 많으면 진행 옆에 알리고, 끝난 뒤 이어서 복습할 수 있다", async () => {
    getTodayReviews.mockResolvedValueOnce(queue([detail()], 3));
    render(<ReviewView />);
    expect(await screen.findByText("오늘 복습할 단어 3개 중 1개")).toBeTruthy();

    await reveal();
    await rate("보통");
    expect(await screen.findByRole("heading", { name: "오늘의 복습을 마쳤습니다" })).toBeTruthy();

    getTodayReviews.mockResolvedValueOnce(queue(cards().slice(1), 2));
    await userEvent.click(screen.getByRole("button", { name: "남은 단어 2개 이어서 복습" }));
    expect(getTodayReviews).toHaveBeenCalledTimes(2);
    expect(await screen.findByText("transient")).toBeTruthy();
  });
});
