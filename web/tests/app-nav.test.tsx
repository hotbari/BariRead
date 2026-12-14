import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

let pathname = "/";
vi.mock("next/navigation", () => ({
  usePathname: () => pathname,
  useRouter: () => ({ replace: vi.fn(), refresh: vi.fn() }),
}));
vi.mock("@/lib/supabase/client", () => ({ createClient: () => ({ auth: {} }) }));

import { BottomNav, SideNav } from "@/components/layout/app-nav";

describe.each([
  ["SideNav", SideNav, "주 메뉴"],
  ["BottomNav", BottomNav, "하단 메뉴"],
])("%s", (_name, Component, navLabel) => {
  it("홈·문서·단어장·복습·학습 통계 링크와 로그아웃 버튼만 보여 준다", () => {
    pathname = "/";
    render(<Component />);

    const links = screen.getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href")]);
    expect(links).toEqual([
      ["홈", "/"],
      ["문서", "/documents"],
      ["단어장", "/vocabulary"],
      ["복습", "/review"],
      ["학습 통계", "/stats"],
    ]);
    expect(screen.getByRole("button", { name: "로그아웃" })).toBeTruthy();
    expect(screen.getByRole("navigation", { name: navLabel })).toBeTruthy();
  });

  it("현재 경로의 링크에만 aria-current=page를 표시한다", () => {
    pathname = "/documents";
    render(<Component />);

    const nav = screen.getAllByRole("link");
    const current = nav.filter((a) => a.getAttribute("aria-current") === "page");
    expect(current.map((a) => a.textContent)).toEqual(["문서"]);
    expect(within(document.body).getByRole("link", { name: "홈" }).getAttribute("aria-current")).toBeNull();
  });

  it.each([
    ["/vocabulary", "단어장"],
    ["/vocabulary/v1", "단어장"],
    ["/review", "복습"],
    ["/stats", "학습 통계"],
  ])("%s에서는 %s 링크만 현재 위치로 표시한다", (path, label) => {
    pathname = path;
    render(<Component />);

    const current = screen.getAllByRole("link").filter((a) => a.getAttribute("aria-current") === "page");
    expect(current.map((a) => a.textContent)).toEqual([label]);
  });
});
