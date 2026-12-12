import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const getSession = vi.fn();
vi.mock("@/lib/supabase/client", () => ({
  createClient: () => ({ auth: { getSession } }),
}));

import { ApiError, apiFetch } from "@/lib/api/client";

const fetchMock = vi.fn();

const jsonResponse = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

describe("apiFetch", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test");
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
    fetchMock.mockReset();
    getSession.mockReset();
  });

  it("Supabase 세션의 access token을 Authorization: Bearer 헤더로 보낸다", async () => {
    getSession.mockResolvedValue({ data: { session: { access_token: "jwt-123" } } });
    fetchMock.mockResolvedValue(jsonResponse({ id: "u1" }));

    await apiFetch("/me");

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://api.test/api/v1/me");
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer jwt-123");
  });

  it("호출자가 넘긴 옵션과 헤더를 유지하면서 Authorization을 덧붙인다", async () => {
    getSession.mockResolvedValue({ data: { session: { access_token: "jwt-123" } } });
    fetchMock.mockResolvedValue(jsonResponse({}));

    await apiFetch("/documents", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: "{}",
    });

    const [, init] = fetchMock.mock.calls[0];
    const headers = new Headers(init.headers);
    expect(init.method).toBe("POST");
    expect(headers.get("Content-Type")).toBe("application/json");
    expect(headers.get("Authorization")).toBe("Bearer jwt-123");
  });

  it("세션이 없으면 Authorization 헤더 없이 요청한다", async () => {
    getSession.mockResolvedValue({ data: { session: null } });
    fetchMock.mockResolvedValue(jsonResponse({}));

    await apiFetch("/me");

    const [, init] = fetchMock.mock.calls[0];
    expect(new Headers(init.headers).has("Authorization")).toBe(false);
  });

  it("기본 주소는 http://localhost:8000이고 끝의 슬래시는 중복되지 않는다", async () => {
    getSession.mockResolvedValue({ data: { session: null } });
    fetchMock.mockImplementation(async () => jsonResponse({}));

    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "");
    await apiFetch("/me");
    expect(fetchMock.mock.calls[0][0]).toBe("http://localhost:8000/api/v1/me");

    vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test/");
    await apiFetch("/me");
    expect(fetchMock.mock.calls[1][0]).toBe("http://api.test/api/v1/me");
  });

  it("성공 응답은 JSON으로 파싱해 돌려준다", async () => {
    getSession.mockResolvedValue({ data: { session: null } });
    fetchMock.mockResolvedValue(jsonResponse({ id: "u1" }));

    await expect(apiFetch("/me")).resolves.toEqual({ id: "u1" });
  });

  it("401 응답은 status 401인 ApiError로 던진다", async () => {
    getSession.mockResolvedValue({ data: { session: { access_token: "expired" } } });
    fetchMock.mockResolvedValue(jsonResponse({ detail: "Unauthorized" }, 401));

    const error = await apiFetch("/me").catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(401);
  });

  it("실패 응답의 JSON 본문은 ApiError.body로, JSON이 아니면 undefined로 담는다", async () => {
    getSession.mockResolvedValue({ data: { session: null } });
    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "dup", document_id: "d1" }, 409));
    fetchMock.mockResolvedValueOnce(new Response("oops", { status: 502 }));

    const withBody = await apiFetch("/documents").catch((e: unknown) => e);
    const withoutBody = await apiFetch("/documents").catch((e: unknown) => e);

    expect((withBody as ApiError).body).toEqual({ detail: "dup", document_id: "d1" });
    expect((withoutBody as ApiError).body).toBeUndefined();
  });

  it("Retry-After 헤더(초)는 ApiError.retryAfter로 담고, 없거나 숫자가 아니면 undefined", async () => {
    getSession.mockResolvedValue({ data: { session: null } });
    fetchMock.mockResolvedValueOnce(new Response("{}", { status: 503, headers: { "Retry-After": "7" } }));
    fetchMock.mockResolvedValueOnce(new Response("{}", { status: 503, headers: { "Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT" } }));
    fetchMock.mockResolvedValueOnce(new Response("{}", { status: 503 }));

    const errors: ApiError[] = [];
    for (let i = 0; i < 3; i++) errors.push((await apiFetch("/x").catch((e: unknown) => e)) as ApiError);

    expect(errors.map((e) => e.retryAfter)).toEqual([7, undefined, undefined]);
  });

  it("204 응답은 본문 없이 undefined로 돌려준다", async () => {
    getSession.mockResolvedValue({ data: { session: null } });
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

    await expect(apiFetch("/documents/d1", { method: "DELETE" })).resolves.toBeUndefined();
  });
});
