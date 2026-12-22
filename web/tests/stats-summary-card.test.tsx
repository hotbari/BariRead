import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const getStatsSummary = vi.hoisted(() => vi.fn());
const getTodayReviews = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api/stats", () => ({ getStatsSummary }));
vi.mock("@/lib/api/reviews", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/reviews")>()),
  getTodayReviews,
}));

// 홈의 최근 읽은 문서 카드는 이 파일의 대상이 아니므로 제목만 남기고 대체한다.
vi.mock("@/components/home/recent-documents-card", () => ({ RecentDocumentsCard: () => <h2>최근 읽은 문서</h2> }));

import HomePage from "@/app/(app)/page";
import { emptyStats, stats } from "./stats-fixtures";

beforeEach(() => {
  getStatsSummary.mockReset();
  getTodayReviews.mockReset();
  getTodayReviews.mockResolvedValue({ items: [], total_due: 0, daily_limit: 20, done_today: 0, limit_reached: false });
});

describe("홈의 학습 통계 카드", () => {
  it("저장한 단어 수와 이번 주 복습 수를 보이고 /stats로 연결한다", async () => {
    getStatsSummary.mockResolvedValue(stats());
    render(<HomePage />);

    const heading = await screen.findByRole("heading", { name: "학습 통계" });
    const card = heading.closest("section")!;
    expect(card.textContent).toContain("저장한 단어 20개");
    expect(card.textContent).toContain("이번 주 복습 8회");
    expect(screen.getByRole("link", { name: "학습 통계 보기" }).getAttribute("href")).toBe("/stats");
  });

  it("기록이 없어도 0으로 보여 주고 링크는 유지한다", async () => {
    getStatsSummary.mockResolvedValue(emptyStats());
    render(<HomePage />);

    expect(await screen.findByText("0개", { selector: "strong" })).toBeTruthy();
    expect(screen.getByText("0회", { selector: "strong" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "학습 통계 보기" })).toBeTruthy();
  });

  it("통계 오류는 이 카드에만 보이고 홈의 다른 카드는 그대로이며, 다시 시도할 수 있다", async () => {
    getTodayReviews.mockResolvedValue({ items: [{ id: "v1" }, { id: "v2" }, { id: "v3" }, { id: "v4" }], total_due: 4, daily_limit: 20, done_today: 0, limit_reached: false });
    getStatsSummary.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    render(<HomePage />);

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("학습 통계를 불러오지 못했습니다");
    expect(screen.getByRole("heading", { name: "홈" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "최근 읽은 문서" })).toBeTruthy();
    expect(await screen.findByText("4개")).toBeTruthy();
    expect(screen.getByRole("link", { name: "복습 시작" })).toBeTruthy();

    getStatsSummary.mockResolvedValueOnce(stats());
    await userEvent.click(screen.getByRole("button", { name: "다시 시도" }));
    expect(await screen.findByRole("link", { name: "학습 통계 보기" })).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("오늘의 복습 오류도 통계 카드에 영향을 주지 않는다", async () => {
    getTodayReviews.mockRejectedValue(new TypeError("Failed to fetch"));
    getStatsSummary.mockResolvedValue(stats());
    render(<HomePage />);

    expect(await screen.findByRole("link", { name: "학습 통계 보기" })).toBeTruthy();
    expect((await screen.findByRole("alert")).textContent).toContain("복습할 단어 수를 불러오지 못했습니다");
  });
});
