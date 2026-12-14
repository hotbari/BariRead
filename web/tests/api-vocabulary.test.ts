import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/supabase/client", () => ({
  createClient: () => ({ auth: { getSession: async () => ({ data: { session: { access_token: "jwt" } } }) } }),
}));

import type { SelectionRequest, WordAnalysis } from "@/lib/api/ai";
import { ApiError } from "@/lib/api/client";
import { getTodayReviews, recordReview, ReviewNotDueError, ReviewWordMissingError } from "@/lib/api/reviews";
import {
  deleteVocabulary,
  describeSaveError,
  describeVocabularyError,
  getVocabulary,
  listVocabulary,
  saveWord,
  SaveConflictError,
  SaveInvalidError,
  SaveTooLongError,
  VocabularyNotFoundError,
} from "@/lib/api/vocabulary";

const fetchMock = vi.fn();
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const selection: SelectionRequest = {
  document_id: "d1",
  segment_id: "s1",
  selected_text: "ephemeral",
  start_offset: 3,
  end_offset: 12,
};
const analysis = {
  lemma: "ephemeral",
  part_of_speech: "형용사",
  contextual_meaning: "덧없는",
  dictionary_definition: "lasting a very short time",
  etymology: null,
  etymology_uncertain: true,
  related_words: [{ word: "ephemera", relation: "명사형" }],
  example_sentences: [{ category: "general", sentence: "Fame is ephemeral.", translation: "명성은 덧없다." }],
  similar_words: [{ word: "transient", difference: "더 격식 있는 표현" }],
  selected_text: "ephemeral",
  context: { previous_sentence: null, sentence: "An ephemeral joy.", next_sentence: null },
  ai_generated: true,
  cached: false,
  model: "m",
} satisfies WordAnalysis;

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test");
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  fetchMock.mockReset();
});

describe("saveWord", () => {
  it("선택 정보와 분석 결과 필드만 보낸다(문맥 문장·분석 전용 필드는 보내지 않는다)", async () => {
    fetchMock.mockResolvedValue(json({ outcome: "CREATED" }, 201));

    await saveWord(selection, analysis);

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://api.test/api/v1/vocabulary");
    expect(init.method).toBe("POST");
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer jwt");
    expect(JSON.parse(init.body)).toEqual({
      document_id: "d1",
      segment_id: "s1",
      selected_text: "ephemeral",
      start_offset: 3,
      end_offset: 12,
      lemma: "ephemeral",
      part_of_speech: "형용사",
      contextual_meaning: "덧없는",
      dictionary_definition: "lasting a very short time",
      etymology: null,
      etymology_uncertain: true,
      related_words: [{ word: "ephemera", relation: "명사형" }],
      example_sentences: [{ category: "general", sentence: "Fame is ephemeral.", translation: "명성은 덧없다." }],
    });
  });

  it.each([
    [404, VocabularyNotFoundError],
    [409, SaveConflictError],
    [413, SaveTooLongError],
    [422, SaveInvalidError],
  ])("%i 응답을 코드별 오류로 바꾼다", async (status, errorClass) => {
    fetchMock.mockResolvedValue(json({ detail: "x" }, status));
    await expect(saveWord(selection, analysis)).rejects.toBeInstanceOf(errorClass);
  });

  it("그 밖의 상태 코드와 네트워크 오류는 그대로 던진다", async () => {
    fetchMock.mockResolvedValueOnce(json({}, 500));
    await expect(saveWord(selection, analysis)).rejects.toMatchObject({ status: 500 });
    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await expect(saveWord(selection, analysis)).rejects.toBeInstanceOf(TypeError);
  });
});

describe("describeSaveError", () => {
  it("413·422·404는 같은 요청을 다시 보내도 같으므로 재시도를 권하지 않고 409·그 밖은 권한다", () => {
    expect(describeSaveError(new SaveTooLongError(undefined))).toMatchObject({ retryable: false, message: expect.stringContaining("너무 깁니다") });
    expect(describeSaveError(new SaveInvalidError(undefined)).retryable).toBe(false);
    expect(describeSaveError(new VocabularyNotFoundError(undefined)).retryable).toBe(false);
    expect(describeSaveError(new SaveConflictError(undefined)).retryable).toBe(true);
    expect(describeSaveError(new TypeError("Failed to fetch"))).toMatchObject({ retryable: true, message: expect.stringContaining("저장하지 못했습니다") });
  });
});

describe("목록·상세·삭제", () => {
  it("listVocabulary는 값이 있는 필터만 쿼리로 보낸다", async () => {
    fetchMock.mockImplementation(async () => json({ items: [], total: 0 }));

    await listVocabulary({ status: "LEARNING", q: "eph", limit: 20, offset: 40 });
    await listVocabulary();

    expect(fetchMock.mock.calls[0][0]).toBe("http://api.test/api/v1/vocabulary?status=LEARNING&q=eph&limit=20&offset=40");
    expect(fetchMock.mock.calls[1][0]).toBe("http://api.test/api/v1/vocabulary");
  });

  it("getVocabulary·deleteVocabulary는 단어 id 경로를 쓰고 삭제의 204는 undefined다", async () => {
    fetchMock.mockResolvedValueOnce(json({ id: "v1", contexts: [] }));
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));

    await expect(getVocabulary("v1")).resolves.toMatchObject({ id: "v1" });
    await expect(deleteVocabulary("v1")).resolves.toBeUndefined();

    expect(fetchMock.mock.calls[0][0]).toBe("http://api.test/api/v1/vocabulary/v1");
    expect(fetchMock.mock.calls[1][0]).toBe("http://api.test/api/v1/vocabulary/v1");
    expect(fetchMock.mock.calls[1][1].method).toBe("DELETE");
  });

  it("describeVocabularyError는 404를 이미 삭제된 단어로, 그 밖은 일반 문구로 보여 준다", () => {
    expect(describeVocabularyError(new ApiError(404, "x"))).toContain("이미 삭제");
    expect(describeVocabularyError(new TypeError("Failed to fetch"))).toContain("처리하지 못했습니다");
  });
});

describe("복습", () => {
  it("getTodayReviews는 /reviews/today를 읽고 하루 한도 필드를 그대로 돌려준다", async () => {
    const body = { items: [], total_due: 4, daily_limit: 20, done_today: 20, limit_reached: true };
    fetchMock.mockResolvedValue(json(body));
    const queue = await getTodayReviews();
    expect(queue).toEqual(body);
    expect(queue.daily_limit).toBe(20);
    expect(queue.done_today).toBe(20);
    expect(queue.limit_reached).toBe(true);
    expect(fetchMock.mock.calls[0][0]).toBe("http://api.test/api/v1/reviews/today");
  });

  it("하위 호환용 limit 필드가 함께 와도 받아들인다", async () => {
    const body = { items: [], total_due: 0, daily_limit: 20, done_today: 0, limit_reached: false, limit: 20 };
    fetchMock.mockResolvedValue(json(body));
    await expect(getTodayReviews()).resolves.toMatchObject({ daily_limit: 20, done_today: 0, limit_reached: false });
  });

  it("recordReview는 vocabulary_id와 rating을 보낸다", async () => {
    fetchMock.mockResolvedValue(json({ review: {}, vocabulary: {} }, 201));
    await recordReview("v1", "GOOD");
    const [, init] = fetchMock.mock.calls[0];
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({ vocabulary_id: "v1", rating: "GOOD" });
  });

  it("409는 ReviewNotDueError, 404는 ReviewWordMissingError로 바꾼다", async () => {
    fetchMock.mockResolvedValueOnce(json({ detail: "not due" }, 409));
    await expect(recordReview("v1", "EASY")).rejects.toBeInstanceOf(ReviewNotDueError);
    fetchMock.mockResolvedValueOnce(json({ detail: "none" }, 404));
    await expect(recordReview("v1", "EASY")).rejects.toBeInstanceOf(ReviewWordMissingError);
  });
});
