import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const getTodayReviews = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api/reviews", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/reviews")>()),
  getTodayReviews,
}));

// 홈의 다른 카드(학습 통계)는 이 파일의 대상이 아니므로 오류가 섞이지 않게 비워 둔다.
vi.mock("@/components/home/stats-summary-card", () => ({ StatsSummaryCard: () => null }));

import HomePage from "@/app/(app)/page";

beforeEach(() => getTodayReviews.mockReset());

describe("홈의 오늘의 복습 카드", () => {
  it("total_due를 보이고 복습 화면으로 연결한다", async () => {
    getTodayReviews.mockResolvedValue({ items: [], total_due: 7, limit: 20 });
    render(<HomePage />);

    expect(await screen.findByText("7개")).toBeTruthy();
    expect(screen.getByRole("link", { name: "복습 시작" }).getAttribute("href")).toBe("/review");
  });

  it("0이면 '오늘 복습할 단어가 없습니다'를 보이고 복습 링크는 없다", async () => {
    getTodayReviews.mockResolvedValue({ items: [], total_due: 0, limit: 20 });
    render(<HomePage />);

    expect(await screen.findByText("오늘 복습할 단어가 없습니다.")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "복습 시작" })).toBeNull();
  });

  it("API 오류는 이 카드에만 표시하고 홈의 나머지는 그대로이며, 다시 시도할 수 있다", async () => {
    getTodayReviews.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    render(<HomePage />);

    expect((await screen.findByRole("alert")).textContent).toContain("불러오지 못했습니다");
    expect(screen.getByRole("heading", { name: "홈" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "최근 읽은 문서" })).toBeTruthy();

    getTodayReviews.mockResolvedValueOnce({ items: [], total_due: 2, limit: 20 });
    await userEvent.click(screen.getByRole("button", { name: "다시 시도" }));
    expect(await screen.findByText("2개")).toBeTruthy();
  });
});
