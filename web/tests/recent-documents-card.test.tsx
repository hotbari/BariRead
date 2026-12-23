import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const listRecentDocuments = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api/documents", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/documents")>()),
  listRecentDocuments,
}));

import { RecentDocumentsCard } from "@/components/home/recent-documents-card";

beforeEach(() => listRecentDocuments.mockReset());

const doc = (id: string, title: string, overrides: Record<string, unknown> = {}) => ({
  id,
  title,
  author: null,
  source_url: null,
  document_type: "PDF",
  source_language: "en",
  status: "READY",
  created_at: "2026-12-01T00:00:00Z",
  failure_code: null,
  failure_message: null,
  published_date: null,
  ...overrides,
});

describe("홈의 최근 읽은 문서 카드", () => {
  it("읽은 문서를 받은 순서대로 보이고 각 문서의 읽기 화면으로 연결한다", async () => {
    listRecentDocuments.mockResolvedValue([doc("d1", "STAIR"), doc("d2", "기사", { document_type: "WEB" })]);
    render(<RecentDocumentsCard />);

    const links = await screen.findAllByRole("link");
    expect(links.map((link) => link.textContent)).toEqual(["STAIRPDF · 읽을 수 있음", "기사웹 · 읽을 수 있음"]);
    expect(links[0].getAttribute("href")).toBe("/documents/d1");
    expect(links[1].getAttribute("href")).toBe("/documents/d2");
  });

  it("읽은 문서가 없으면 안내 문구를 보인다", async () => {
    listRecentDocuments.mockResolvedValue([]);
    render(<RecentDocumentsCard />);

    expect(await screen.findByText("아직 읽은 문서가 없습니다.")).toBeTruthy();
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("불러오지 못하면 오류를 보이고 다시 시도하면 목록을 보인다", async () => {
    listRecentDocuments.mockRejectedValueOnce(new Error("fail")).mockResolvedValueOnce([doc("d1", "STAIR")]);
    render(<RecentDocumentsCard />);

    expect((await screen.findByRole("alert")).textContent).toContain("최근 읽은 문서를 불러오지 못했습니다.");
    await userEvent.click(screen.getByRole("button", { name: "다시 시도" }));

    expect(await screen.findByRole("link", { name: /STAIR/ })).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
