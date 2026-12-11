// @vitest-environment node
import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const getUser = vi.fn();
vi.mock("@supabase/ssr", () => ({
  createServerClient: () => ({ auth: { getUser } }),
}));

import { proxy } from "@/proxy";

const request = (path: string) => new NextRequest(`http://localhost:3000${path}`);
const location = (res: Response) => res.headers.get("location");

describe("proxy (경로 보호)", () => {
  beforeEach(() => {
    vi.stubEnv("NEXT_PUBLIC_SUPABASE_URL", "http://supabase.test");
    vi.stubEnv("NEXT_PUBLIC_SUPABASE_ANON_KEY", "anon-key");
  });
  afterEach(() => {
    vi.unstubAllEnvs();
    getUser.mockReset();
  });

  it.each(["/", "/documents"])("비로그인 상태로 %s에 접근하면 /login으로 보낸다", async (path) => {
    getUser.mockResolvedValue({ data: { user: null }, error: null });

    const res = await proxy(request(path));

    expect(res.status).toBe(307);
    expect(location(res)).toBe("http://localhost:3000/login");
  });

  it("비로그인 상태로 /login에 접근하면 그대로 통과시킨다", async () => {
    getUser.mockResolvedValue({ data: { user: null }, error: null });

    const res = await proxy(request("/login"));

    expect(location(res)).toBeNull();
  });

  it("로그인 상태로 /login에 접근하면 홈으로 보낸다", async () => {
    getUser.mockResolvedValue({ data: { user: { id: "u1" } }, error: null });

    const res = await proxy(request("/login"));

    expect(res.status).toBe(307);
    expect(location(res)).toBe("http://localhost:3000/");
  });

  it("로그인 상태로 보호 경로에 접근하면 그대로 통과시킨다", async () => {
    getUser.mockResolvedValue({ data: { user: { id: "u1" } }, error: null });

    const res = await proxy(request("/documents"));

    expect(location(res)).toBeNull();
  });

  it("Supabase 환경 변수가 비어 있으면 비로그인으로 취급한다", async () => {
    vi.stubEnv("NEXT_PUBLIC_SUPABASE_URL", "");
    vi.stubEnv("NEXT_PUBLIC_SUPABASE_ANON_KEY", "");

    const res = await proxy(request("/documents"));

    expect(location(res)).toBe("http://localhost:3000/login");
    expect(getUser).not.toHaveBeenCalled();
  });
});
