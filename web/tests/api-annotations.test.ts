import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/supabase/client", () => ({
  createClient: () => ({ auth: { getSession: async () => ({ data: { session: { access_token: "jwt" } } }) } }),
}));

import type { SelectionRequest } from "@/lib/api/ai";
import {
  AnnotationInvalidError,
  AnnotationNotFoundError,
  AnnotationTooLongError,
  createAnnotation,
  deleteAnnotation,
  describeAnnotationError,
  listAnnotations,
  updateAnnotation,
} from "@/lib/api/annotations";
import { ApiError } from "@/lib/api/client";
import { deleteVocabularyContext, describeVocabularyError, updateVocabularyNote } from "@/lib/api/vocabulary";

const fetchMock = vi.fn();
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const selection: SelectionRequest = {
  document_id: "d1",
  segment_id: "s1",
  selected_text: "river",
  start_offset: 4,
  end_offset: 9,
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

describe("createAnnotation", () => {
  it("선택 정보와 색·메모를 POST로 보내고 토큰을 붙인다", async () => {
    fetchMock.mockResolvedValue(json({ id: "a1" }, 201));

    await createAnnotation(selection, { color: "GREEN", note: "기억할 것" });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://api.test/api/v1/annotations");
    expect(init.method).toBe("POST");
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer jwt");
    expect(JSON.parse(init.body)).toEqual({ ...selection, color: "GREEN", note: "기억할 것" });
  });

  it("색과 메모를 생략하면 본문에 넣지 않는다(서버가 YELLOW로 저장)", async () => {
    fetchMock.mockResolvedValue(json({ id: "a1" }, 201));

    await createAnnotation(selection);

    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual(selection);
  });

  it.each([
    [404, AnnotationNotFoundError],
    [413, AnnotationTooLongError],
    [422, AnnotationInvalidError],
  ])("%i 응답을 코드별 오류로 바꾼다", async (status, errorClass) => {
    fetchMock.mockResolvedValue(json({ detail: "x" }, status));
    await expect(createAnnotation(selection)).rejects.toBeInstanceOf(errorClass);
  });

  it("그 밖의 상태 코드와 네트워크 오류는 그대로 던진다", async () => {
    fetchMock.mockResolvedValueOnce(json({}, 500));
    await expect(createAnnotation(selection)).rejects.toMatchObject({ status: 500 });
    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await expect(createAnnotation(selection)).rejects.toBeInstanceOf(TypeError);
  });
});

describe("listAnnotations", () => {
  it("문서 id로 500개씩 total까지 읽어 이어 붙인다", async () => {
    const item = (id: string) => ({ id });
    fetchMock
      .mockResolvedValueOnce(json({ items: [item("a1"), item("a2")], total: 3 }))
      .mockResolvedValueOnce(json({ items: [item("a3")], total: 3 }));

    const all = await listAnnotations("d1");

    expect(all.map((a) => a.id)).toEqual(["a1", "a2", "a3"]);
    expect(fetchMock.mock.calls[0][0]).toBe("http://api.test/api/v1/annotations?document_id=d1&limit=500&offset=0");
    expect(fetchMock.mock.calls[1][0]).toBe("http://api.test/api/v1/annotations?document_id=d1&limit=500&offset=2");
  });

  it("빈 페이지가 오면 total과 상관없이 멈춘다", async () => {
    fetchMock.mockResolvedValue(json({ items: [], total: 5 }));
    expect(await listAnnotations("d1")).toEqual([]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("updateAnnotation·deleteAnnotation", () => {
  it("PATCH는 보낸 필드만 본문에 담는다", async () => {
    fetchMock.mockResolvedValue(json({ id: "a1" }));

    await updateAnnotation("a1", { note: null });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://api.test/api/v1/annotations/a1");
    expect(init.method).toBe("PATCH");
    expect(JSON.parse(init.body)).toEqual({ note: null });
  });

  it("DELETE는 204를 받고, 404는 AnnotationNotFoundError다", async () => {
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await expect(deleteAnnotation("a1")).resolves.toBeUndefined();
    expect(fetchMock.mock.calls[0][1].method).toBe("DELETE");

    fetchMock.mockResolvedValueOnce(json({ detail: "x" }, 404));
    await expect(deleteAnnotation("a1")).rejects.toBeInstanceOf(AnnotationNotFoundError);
  });
});

describe("describeAnnotationError", () => {
  it("코드별 문구, 서버 오류, 네트워크 오류를 구분한다", () => {
    expect(describeAnnotationError(new AnnotationTooLongError(undefined))).toContain("너무 깁니다");
    expect(describeAnnotationError(new AnnotationInvalidError(undefined))).toContain("다시 선택");
    expect(describeAnnotationError(new AnnotationNotFoundError(undefined))).toContain("찾을 수 없습니다");
    expect(describeAnnotationError(new ApiError(500, "x"))).toContain("처리하지 못했습니다");
    expect(describeAnnotationError(new TypeError("Failed to fetch"))).toContain("네트워크");
  });
});

describe("단어 메모·문맥 삭제", () => {
  it("메모를 PATCH로 보내고 null이면 지운다", async () => {
    fetchMock.mockResolvedValue(json({ id: "v1", note: null, contexts: [] }));

    await updateVocabularyNote("v1", null);

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://api.test/api/v1/vocabulary/v1");
    expect(init.method).toBe("PATCH");
    expect(JSON.parse(init.body)).toEqual({ note: null });
  });

  it("문맥 하나를 DELETE로 지운다", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));

    await expect(deleteVocabularyContext("v1", "c1")).resolves.toBeUndefined();

    expect(fetchMock.mock.calls[0][0]).toBe("http://api.test/api/v1/vocabulary/v1/contexts/c1");
    expect(fetchMock.mock.calls[0][1].method).toBe("DELETE");
  });

  it("413은 메모가 너무 길다고 안내한다", () => {
    expect(describeVocabularyError(new ApiError(413, "x"))).toContain("너무 깁니다");
  });
});
