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

// 홈의 최근 읽은 문서 카드는 이 파일의 대상이 아니므로 제목만 남기고 대체한다.
vi.mock("@/components/home/recent-documents-card", () => ({ RecentDocumentsCard: () => <h2>최근 읽은 문서</h2> }));

import HomePage from "@/app/(app)/page";

beforeEach(() => getTodayReviews.mockReset());

const queue = (overrides: Record<string, unknown> = {}) => ({ items: [], total_due: 0, daily_limit: 20, done_today: 0, limit_reached: false, ...overrides });
const dueItems = (n: number) => Array.from({ length: n }, (_, i) => ({ id: `v${i}` }));

describe("홈의 오늘의 복습 카드", () => {
  it("오늘 할 수 있는 수(items 길이)를 보이고 복습 화면으로 연결한다", async () => {
    getTodayReviews.mockResolvedValue(queue({ items: dueItems(7), total_due: 7 }));
    render(<HomePage />);

    expect(await screen.findByText("7개")).toBeTruthy();
    expect(screen.getByRole("link", { name: "복습 시작" }).getAttribute("href")).toBe("/review");
  });

  it("기한 지난 단어가 한도보다 많아도 오늘 할 수 있는 수만 보인다", async () => {
    getTodayReviews.mockResolvedValue(queue({ items: dueItems(5), total_due: 30, done_today: 15 }));
    render(<HomePage />);

    expect(await screen.findByText("5개")).toBeTruthy();
    expect(screen.queryByText("30개")).toBeNull();
  });

  it("한도에 닿으면 목표 완료를 보이고 복습 시작 링크는 없다", async () => {
    getTodayReviews.mockResolvedValue(queue({ total_due: 12, done_today: 20, limit_reached: true }));
    render(<HomePage />);

    expect(await screen.findByText("오늘 목표를 마쳤습니다")).toBeTruthy();
    expect(screen.getByText("오늘 20 / 20")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "복습 시작" })).toBeNull();
    expect(screen.queryByText("오늘 복습할 단어가 없습니다.")).toBeNull();
  });

  it("복습할 단어가 없으면 '오늘 복습할 단어가 없습니다'를 보이고 복습 링크는 없다", async () => {
    getTodayReviews.mockResolvedValue(queue());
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

    getTodayReviews.mockResolvedValueOnce(queue({ items: dueItems(2), total_due: 2 }));
    await userEvent.click(screen.getByRole("button", { name: "다시 시도" }));
    expect(await screen.findByText("2개")).toBeTruthy();
  });
});
