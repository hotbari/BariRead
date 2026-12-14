import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const getStatsSummary = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api/stats", () => ({ getStatsSummary }));

import StatsPage from "@/app/(app)/stats/page";
import { emptyStats, stats } from "./stats-fixtures";

beforeEach(() => {
  getStatsSummary.mockReset();
});

/** 이름이 `name`인 영역(section) 안의 `label`(dt) 옆 값(dd) 글자 */
function figure(name: string, label: string) {
  const region = screen.getByRole("region", { name });
  const term = within(region).getByText(label, { selector: "dt" });
  return term.parentElement?.querySelector("dd")?.textContent;
}

describe("학습 통계 화면", () => {
  it("불러오는 동안 안내를 보이고, 통계 API를 호출한다", async () => {
    getStatsSummary.mockReturnValue(new Promise(() => {}));
    render(<StatsPage />);

    expect(screen.getByRole("heading", { level: 1, name: "학습 통계" })).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("불러오는 중");
    expect(getStatsSummary).toHaveBeenCalledTimes(1);
  });

  it("저장 단어 수와 상태별 수(신규·학습 중·숙달)를 보인다", async () => {
    getStatsSummary.mockResolvedValue(stats());
    render(<StatsPage />);

    const region = await screen.findByRole("region", { name: "저장한 단어" });
    expect(within(region).getByText("20개", { selector: "strong" })).toBeTruthy();
    expect(figure("저장한 단어", "신규")).toBe("10개");
    expect(figure("저장한 단어", "학습 중")).toBe("6개");
    expect(figure("저장한 단어", "숙달")).toBe("4개");
    // 색이 아니라 글자로도 비율을 읽을 수 있다.
    expect(within(region).getByText("전체의 50%")).toBeTruthy();
    expect(within(region).getByText("전체의 20%")).toBeTruthy();
  });

  it("이번 주 복습 수와 성공률을 보이고, 주 경계가 UTC라고 안내한다", async () => {
    getStatsSummary.mockResolvedValue(stats());
    render(<StatsPage />);

    await screen.findByRole("region", { name: "이번 주 복습" });
    expect(figure("이번 주 복습", "복습한 횟수")).toBe("8회");
    expect(figure("이번 주 복습", "성공률")).toBe("75%");
    const region = screen.getByRole("region", { name: "이번 주 복습" });
    expect(within(region).getByText("8회 중 6회 성공")).toBeTruthy();
    expect(within(region).getByText("UTC 월요일 00:00", { exact: false })).toBeTruthy();
  });

  it("독서 활동(읽은 문서 수·독서 세션 수)을 보인다", async () => {
    getStatsSummary.mockResolvedValue(stats());
    render(<StatsPage />);

    await screen.findByRole("region", { name: "독서 활동" });
    expect(figure("독서 활동", "읽은 문서")).toBe("3개");
    expect(figure("독서 활동", "독서 세션")).toBe("11회");
  });

  it("자주 틀리는 단어를 순서대로 보이고 각각 단어장 상세로 연결한다", async () => {
    getStatsSummary.mockResolvedValue(stats());
    render(<StatsPage />);

    const region = await screen.findByRole("region", { name: "자주 틀리는 단어" });
    const links = within(region).getAllByRole("link");
    expect(links.map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["ephemeral다시 5회", "/vocabulary/v1"],
      ["ubiquitous다시 2회", "/vocabulary/v2"],
    ]);
  });

  it("긴 영어 단어가 폭을 밀어내지 않게 줄바꿈을 허용한다", async () => {
    const term = "pneumonoultramicroscopicsilicovolcanoconiosis";
    getStatsSummary.mockResolvedValue(stats({ frequently_missed: [{ vocabulary_id: "v9", term, again_count: 1 }] }));
    render(<StatsPage />);

    expect((await screen.findByText(term)).className).toContain("[overflow-wrap:anywhere]");
  });

  it("틀린 단어가 없으면 그 카드에만 안내를 보이고 목록은 없다", async () => {
    getStatsSummary.mockResolvedValue(stats({ frequently_missed: [] }));
    render(<StatsPage />);

    const region = await screen.findByRole("region", { name: "자주 틀리는 단어" });
    expect(within(region).getByText("복습에서 ‘다시’를 고른 단어가 아직 없습니다.")).toBeTruthy();
    expect(within(region).queryByRole("list")).toBeNull();
    // 기록이 있으므로 전체 빈 상태 안내는 없다.
    expect(screen.queryByText("아직 쌓인 학습 기록이 없습니다.")).toBeNull();
  });

  it("기록이 하나도 없으면 빈 상태 안내와 문서 링크를 보이고, 성공률 자리에 '아직 복습 기록이 없습니다'를 쓴다", async () => {
    getStatsSummary.mockResolvedValue(emptyStats());
    render(<StatsPage />);

    expect(await screen.findByText("아직 쌓인 학습 기록이 없습니다.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "문서 열기" }).getAttribute("href")).toBe("/documents");
    expect(figure("저장한 단어", "신규")).toBe("0개");
    expect(figure("이번 주 복습", "복습한 횟수")).toBe("0회");
    expect(figure("이번 주 복습", "성공률")).toBe("아직 복습 기록이 없습니다");
    expect(screen.queryByText("NaN", { exact: false })).toBeNull();
    expect(screen.getAllByText("전체의 0%")).toHaveLength(3);
  });

  it("저장 단어는 있고 이번 주 복습만 없으면 성공률 자리에 안내하고 빈 상태 배너는 없다", async () => {
    const base = stats();
    getStatsSummary.mockResolvedValue(
      stats({ reviews_this_week: { ...base.reviews_this_week, review_count: 0, success_count: 0, success_rate: null } }),
    );
    render(<StatsPage />);

    await screen.findByRole("region", { name: "이번 주 복습" });
    expect(figure("이번 주 복습", "성공률")).toBe("아직 복습 기록이 없습니다");
    expect(screen.queryByText("아직 쌓인 학습 기록이 없습니다.")).toBeNull();
  });

  it("성공률 0%는 '기록 없음'이 아니라 0%로 보인다", async () => {
    const base = stats();
    getStatsSummary.mockResolvedValue(
      stats({ reviews_this_week: { ...base.reviews_this_week, review_count: 4, success_count: 0, success_rate: 0 } }),
    );
    render(<StatsPage />);

    await screen.findByRole("region", { name: "이번 주 복습" });
    expect(figure("이번 주 복습", "성공률")).toBe("0%");
  });

  it("실력을 진단하거나 단정하는 문구를 쓰지 않는다", async () => {
    getStatsSummary.mockResolvedValue(stats());
    render(<StatsPage />);
    await screen.findByRole("region", { name: "독서 활동" });

    expect(document.body.textContent).not.toMatch(/수준|진단|레벨|등급/);
  });

  it("오류는 화면 안에 안내하고, 다시 시도하면 통계를 보인다", async () => {
    getStatsSummary.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    render(<StatsPage />);

    expect((await screen.findByRole("alert")).textContent).toContain("불러오지 못했습니다");
    expect(screen.getByRole("heading", { level: 1, name: "학습 통계" })).toBeTruthy();

    getStatsSummary.mockResolvedValueOnce(stats());
    await userEvent.click(screen.getByRole("button", { name: "다시 시도" }));

    expect(await screen.findByRole("region", { name: "독서 활동" })).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(getStatsSummary).toHaveBeenCalledTimes(2);
  });
});
