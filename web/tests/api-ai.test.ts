import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/supabase/client", () => ({
  createClient: () => ({ auth: { getSession: async () => ({ data: { session: { access_token: "jwt" } } }) } }),
}));

import {
  AiBusyError,
  AiDailyLimitError,
  AiError,
  AiInvalidResponseError,
  AiProviderError,
  AiRefusedError,
  AiTimeoutError,
  AiUnavailableError,
  analyzeSentence,
  analyzeWord,
  describeAiError,
  DocumentNotReadyError,
  getAiUsage,
  SelectionMismatchError,
  SelectionNotFoundError,
  SelectionTooLongError,
  type SelectionRequest,
} from "@/lib/api/ai";
import { ApiError } from "@/lib/api/client";
import {
  getFullTranslation,
  listTranslations,
  startFullTranslation,
  translateSelection,
} from "@/lib/api/translations";

const fetchMock = vi.fn();
const json = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });

const request: SelectionRequest = {
  document_id: "d1",
  segment_id: "s1",
  selected_text: "river",
  start_offset: 3,
  end_offset: 8,
};

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test");
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  fetchMock.mockReset();
});

describe("요청", () => {
  it("단어·문장 분석과 선택 번역은 문서·세그먼트·선택·오프셋만 JSON으로 보낸다(문맥은 서버가 만든다)", async () => {
    fetchMock.mockImplementation(async () => json({}));

    await analyzeWord(request);
    await analyzeSentence(request);
    await translateSelection(request);

    const calls = fetchMock.mock.calls.map(([url, init]) => [url, init.method, JSON.parse(init.body)]);
    expect(calls).toEqual([
      ["http://api.test/api/v1/ai/word-analysis", "POST", request],
      ["http://api.test/api/v1/ai/sentence-analysis", "POST", request],
      ["http://api.test/api/v1/translations", "POST", request],
    ]);
    expect(new Headers(fetchMock.mock.calls[0][1].headers).get("Authorization")).toBe("Bearer jwt");
  });

  it("AbortSignal을 fetch에 넘긴다", async () => {
    fetchMock.mockResolvedValue(json({}));
    const controller = new AbortController();

    await analyzeWord(request, { signal: controller.signal });

    expect(fetchMock.mock.calls[0][1].signal).toBe(controller.signal);
  });

  it("사용량·번역 목록·전체 번역 요청과 상태 조회의 경로와 본문", async () => {
    fetchMock.mockImplementation(async () => json({}));

    await getAiUsage();
    await listTranslations({ document_id: "d1", limit: 5 });
    await startFullTranslation({ document_id: "d1", retry_failed: true });
    await getFullTranslation("d1");

    const [usage, list, start, status] = fetchMock.mock.calls;
    expect(usage[0]).toBe("http://api.test/api/v1/ai/usage");
    expect(list[0]).toBe("http://api.test/api/v1/translations?document_id=d1&limit=5");
    expect(start[0]).toBe("http://api.test/api/v1/translations/full");
    expect(JSON.parse(start[1].body)).toEqual({ document_id: "d1", retry_failed: true });
    expect(status[0]).toBe("http://api.test/api/v1/translations/full/d1");
  });
});

describe("오류 코드별 클래스", () => {
  const cases: [number, Record<string, unknown>, new (...args: never[]) => Error][] = [
    [422, { detail: "x", code: "AI_REFUSED", retryable: false }, AiRefusedError],
    [502, { detail: "x", code: "AI_INVALID_RESPONSE", retryable: true }, AiInvalidResponseError],
    [503, { detail: "x", code: "AI_UNAVAILABLE", retryable: true }, AiUnavailableError],
    [504, { detail: "x", code: "AI_TIMEOUT", retryable: true }, AiTimeoutError],
    [502, { detail: "x", code: "AI_PROVIDER_ERROR", retryable: false }, AiProviderError],
    [503, { detail: "x", code: "AI_BUSY", retryable: true }, AiBusyError],
    [404, { detail: "x" }, SelectionNotFoundError],
    [409, { detail: "x" }, DocumentNotReadyError],
    [413, { detail: "x" }, SelectionTooLongError],
    [422, { detail: [{ msg: "x" }] }, SelectionMismatchError],
  ];

  it.each(cases)("%i %o → 코드별 클래스와 한국어 문구", async (status, body, ErrorClass) => {
    fetchMock.mockResolvedValue(json(body, status));

    const error = await analyzeWord(request).catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ErrorClass);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(status);
    expect((error as ApiError).message).toMatch(/[가-힣]/);
    expect((error as ApiError).body).toEqual(body);
  });

  it("AI 오류의 retryable은 서버 본문 값을 따른다", async () => {
    fetchMock.mockResolvedValueOnce(json({ detail: "x", code: "AI_UNAVAILABLE", retryable: true }, 503));
    fetchMock.mockResolvedValueOnce(json({ detail: "x", code: "AI_REFUSED", retryable: false }, 422));

    const unavailable = (await analyzeWord(request).catch((e: unknown) => e)) as AiError;
    const refused = (await analyzeWord(request).catch((e: unknown) => e)) as AiError;

    expect([unavailable.retryable, refused.retryable]).toEqual([true, false]);
  });

  it("503의 Retry-After(초)를 보존한다", async () => {
    fetchMock.mockResolvedValue(json({ detail: "x", code: "AI_BUSY", retryable: true }, 503, { "Retry-After": "12" }));

    const error = (await analyzeWord(request).catch((e: unknown) => e)) as AiBusyError;

    expect(error.retryAfter).toBe(12);
    expect(describeAiError(error)).toMatchObject({ retryable: true, retryAfter: 12, limitReached: false });
  });

  it("429는 resets_at과 Retry-After를 보존하고 재시도할 수 없는 한도 초과로 구분된다", async () => {
    fetchMock.mockResolvedValue(
      json({ detail: "한도", code: "AI_DAILY_LIMIT", retryable: false, resets_at: "2026-12-12T00:00:00Z" }, 429, {
        "Retry-After": "3600",
      }),
    );

    const error = (await analyzeSentence(request).catch((e: unknown) => e)) as AiDailyLimitError;

    expect(error).toBeInstanceOf(AiDailyLimitError);
    expect(error.resetsAt).toBe("2026-12-12T00:00:00Z");
    expect(error.retryAfter).toBe(3600);
    expect(describeAiError(error)).toMatchObject({ limitReached: true, retryable: false, resetsAt: "2026-12-12T00:00:00Z" });
  });

  it("429 본문에 resets_at이 없으면 Retry-After로 초기화 시각을 계산한다", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-11T12:00:00Z"));
    try {
      fetchMock.mockResolvedValue(json({ detail: "한도" }, 429, { "Retry-After": "60" }));

      const error = (await translateSelection(request).catch((e: unknown) => e)) as AiDailyLimitError;

      expect(error.resetsAt).toBe("2026-12-11T12:01:00.000Z");
    } finally {
      vi.useRealTimers();
    }
  });

  it("전체 번역 요청의 409(이미 진행 중 등)는 상태 코드를 유지한다", async () => {
    fetchMock.mockResolvedValue(json({ detail: "진행 중" }, 409));

    const error = (await startFullTranslation({ document_id: "d1" }).catch((e: unknown) => e)) as ApiError;

    expect(error.status).toBe(409);
  });

  it("알 수 없는 오류(네트워크 등)는 그대로 던지고 화면에서는 재시도 가능으로 본다", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));

    const error = await analyzeWord(request).catch((e: unknown) => e);

    expect(error).toBeInstanceOf(TypeError);
    expect(describeAiError(error)).toMatchObject({ retryable: true, limitReached: false });
  });

  it("거부와 선택 오류는 다시 시도 버튼을 보이지 않는다", () => {
    expect(describeAiError(new AiRefusedError({}, false)).retryable).toBe(false);
    expect(describeAiError(new SelectionMismatchError({})).retryable).toBe(false);
    expect(describeAiError(new SelectionTooLongError({})).retryable).toBe(false);
  });
});
