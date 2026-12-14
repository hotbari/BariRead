import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/supabase/client", () => ({
  createClient: () => ({ auth: { getSession: async () => ({ data: { session: { access_token: "jwt" } } }) } }),
}));

import {
  AiBusyError,
  AiDailyLimitError,
  AiError,
  AiRefusedError,
  createPersonalizedExamples,
  describeAiError,
  PersonalizedWordNotFoundError,
} from "@/lib/api/ai";
import { ApiError } from "@/lib/api/client";
import { getStatsSummary } from "@/lib/api/stats";

const fetchMock = vi.fn();
const json = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test");
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  fetchMock.mockReset();
});

describe("getStatsSummary", () => {
  it("GET /stats/summary를 Bearer와 함께 호출하고 본문을 그대로 돌려준다", async () => {
    const body = { as_of: "2026-12-14T00:00:00Z" };
    fetchMock.mockResolvedValue(json(body));
    const controller = new AbortController();

    await expect(getStatsSummary({ signal: controller.signal })).resolves.toEqual(body);

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://api.test/api/v1/stats/summary");
    expect(init.method).toBeUndefined();
    expect(init.signal).toBe(controller.signal);
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer jwt");
  });

  it("실패는 ApiError로 던진다", async () => {
    fetchMock.mockResolvedValue(json({ detail: "x" }, 500));

    const error = await getStatsSummary().catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(500);
  });
});

describe("createPersonalizedExamples", () => {
  it("vocabulary_id만 JSON으로 POST한다", async () => {
    fetchMock.mockResolvedValue(json({ examples: [] }));
    const controller = new AbortController();

    await createPersonalizedExamples("v1", { signal: controller.signal });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://api.test/api/v1/ai/personalized-examples");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ vocabulary_id: "v1" });
    expect(init.signal).toBe(controller.signal);
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer jwt");
  });

  it("404는 단어를 찾을 수 없다는 문구의 오류로 바꾼다(문서·문단 문구가 아님)", async () => {
    fetchMock.mockResolvedValue(json({ detail: "not found" }, 404));

    const error = await createPersonalizedExamples("v1").catch((e: unknown) => e);

    expect(error).toBeInstanceOf(PersonalizedWordNotFoundError);
    expect((error as ApiError).status).toBe(404);
    expect((error as ApiError).message).toContain("저장한 단어");
    expect(describeAiError(error)).toMatchObject({ retryable: false, limitReached: false });
  });

  it("429는 초기화 시각을 가진 한도 초과 오류다", async () => {
    fetchMock.mockResolvedValue(
      json({ detail: "한도", code: "AI_DAILY_LIMIT", retryable: false, resets_at: "2026-12-15T00:00:00Z" }, 429, {
        "Retry-After": "600",
      }),
    );

    const error = await createPersonalizedExamples("v1").catch((e: unknown) => e);

    expect(error).toBeInstanceOf(AiDailyLimitError);
    expect((error as AiDailyLimitError).resetsAt).toBe("2026-12-15T00:00:00Z");
  });

  it("503 AI_BUSY는 Retry-After와 재시도 가능을 보존한다", async () => {
    fetchMock.mockResolvedValue(json({ detail: "x", code: "AI_BUSY", retryable: true }, 503, { "Retry-After": "7" }));

    const error = await createPersonalizedExamples("v1").catch((e: unknown) => e);

    expect(error).toBeInstanceOf(AiBusyError);
    expect(describeAiError(error)).toMatchObject({ retryable: true, retryAfter: 7 });
  });

  it("422 AI_REFUSED는 '선택 영역'이 아니라 단어 예문 문구이고 재시도하지 않는다", async () => {
    fetchMock.mockResolvedValue(json({ detail: "x", code: "AI_REFUSED", retryable: false }, 422));

    const error = await createPersonalizedExamples("v1").catch((e: unknown) => e);

    expect(error).toBeInstanceOf(AiError);
    expect(error).not.toBeInstanceOf(AiRefusedError);
    expect((error as AiError).code).toBe("AI_REFUSED");
    expect((error as AiError).message).toContain("예문");
    expect((error as AiError).message).not.toContain("선택");
    expect(describeAiError(error).retryable).toBe(false);
  });

  it("네트워크 오류는 그대로 던진다", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));

    await expect(createPersonalizedExamples("v1")).rejects.toBeInstanceOf(TypeError);
  });
});
