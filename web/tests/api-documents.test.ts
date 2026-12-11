import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/supabase/client", () => ({
  createClient: () => ({ auth: { getSession: async () => ({ data: { session: { access_token: "jwt" } } }) } }),
}));

import { ApiError } from "@/lib/api/client";
import {
  createPdfDocument,
  createWebDocument,
  deleteDocument,
  DuplicateDocumentError,
  fetchDocumentFile,
  FileTooLargeError,
  listSegments,
  UnsupportedDocumentError,
  updateDocument,
} from "@/lib/api/documents";
import {
  createReadingSession,
  getReadingPosition,
  parseReadingPosition,
  updateReadingSession,
} from "@/lib/api/reading";

const fetchMock = vi.fn();
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  vi.stubEnv("NEXT_PUBLIC_API_BASE_URL", "http://api.test");
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  fetchMock.mockReset();
});

describe("문서 등록", () => {
  it("PDF는 multipart/form-data로 file·title·author를 보내고 Content-Type은 직접 정하지 않는다", async () => {
    fetchMock.mockResolvedValue(json({ id: "d1" }, 201));
    const file = new File(["%PDF-"], "a.pdf", { type: "application/pdf" });

    await createPdfDocument(file, { title: "제목", author: "저자" });

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://api.test/api/v1/documents");
    expect(init.method).toBe("POST");
    expect(init.body).toBeInstanceOf(FormData);
    expect((init.body as FormData).get("file")).toBeInstanceOf(File);
    expect((init.body as FormData).get("title")).toBe("제목");
    expect((init.body as FormData).get("author")).toBe("저자");
    expect(new Headers(init.headers).has("Content-Type")).toBe(false);
  });

  it("PDF에서 비워 둔 제목·작성자는 보내지 않는다", async () => {
    fetchMock.mockResolvedValue(json({ id: "d1" }, 201));

    await createPdfDocument(new File(["%PDF-"], "a.pdf"), { title: "", author: undefined });

    const form = fetchMock.mock.calls[0][1].body as FormData;
    expect(form.has("title")).toBe(false);
    expect(form.has("author")).toBe(false);
  });

  it("URL은 application/json으로 보낸다", async () => {
    fetchMock.mockResolvedValue(json({ id: "d2" }, 201));

    await createWebDocument("https://example.com/a", { title: "글" });

    const [, init] = fetchMock.mock.calls[0];
    expect(new Headers(init.headers).get("Content-Type")).toBe("application/json");
    expect(JSON.parse(init.body)).toEqual({ url: "https://example.com/a", title: "글" });
  });

  it("409는 기존 문서 id를 담은 DuplicateDocumentError로 던진다", async () => {
    fetchMock.mockResolvedValue(json({ detail: "dup", document_id: "old-id" }, 409));

    const error = await createWebDocument("https://example.com/a").catch((e: unknown) => e);

    expect(error).toBeInstanceOf(DuplicateDocumentError);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as DuplicateDocumentError).documentId).toBe("old-id");
  });

  it("413은 FileTooLargeError, 415는 UnsupportedDocumentError로 구분한다", async () => {
    fetchMock.mockResolvedValueOnce(json({ detail: "big" }, 413));
    fetchMock.mockResolvedValueOnce(json({ detail: "not pdf" }, 415));
    const file = new File(["x"], "a.pdf");

    expect(await createPdfDocument(file).catch((e: unknown) => e)).toBeInstanceOf(FileTooLargeError);
    expect(await createPdfDocument(file).catch((e: unknown) => e)).toBeInstanceOf(UnsupportedDocumentError);
  });

  it("그 밖의 실패(422 등)는 status를 가진 ApiError 그대로 던진다", async () => {
    fetchMock.mockResolvedValue(json({ detail: [] }, 422));

    const error = await createWebDocument("ftp://x").catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error).not.toBeInstanceOf(DuplicateDocumentError);
    expect((error as ApiError).status).toBe(422);
  });
});

describe("문서 조회·수정·삭제", () => {
  it("PATCH로 제목을 바꾸고 DELETE는 204를 undefined로 돌려준다", async () => {
    fetchMock.mockResolvedValueOnce(json({ id: "d1", title: "새 제목" }));
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));

    await updateDocument("d1", { title: "새 제목" });
    await expect(deleteDocument("d1")).resolves.toBeUndefined();

    expect(fetchMock.mock.calls[0][0]).toBe("http://api.test/api/v1/documents/d1");
    expect(fetchMock.mock.calls[0][1].method).toBe("PATCH");
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ title: "새 제목" });
    expect(fetchMock.mock.calls[1][1].method).toBe("DELETE");
  });

  it("세그먼트는 limit·offset 쿼리로 요청하고 PDF 원본은 바이트로 읽는다", async () => {
    fetchMock.mockResolvedValueOnce(json({ items: [], total: 0 }));
    fetchMock.mockResolvedValueOnce(new Response(new Uint8Array([37, 80, 68, 70])));

    await listSegments("d1", { limit: 500, offset: 500 });
    const bytes = await fetchDocumentFile("d1");

    expect(fetchMock.mock.calls[0][0]).toBe("http://api.test/api/v1/documents/d1/segments?limit=500&offset=500");
    expect(fetchMock.mock.calls[1][0]).toBe("http://api.test/api/v1/documents/d1/file");
    expect(new Uint8Array(bytes)).toEqual(new Uint8Array([37, 80, 68, 70]));
  });
});

describe("독서 세션·위치", () => {
  it("세션은 document_id로 생성하고 위치는 PATCH로 갱신한다", async () => {
    fetchMock.mockImplementation(async () => json({ id: "s1" }, 201));

    await createReadingSession("d1");
    await updateReadingSession("s1", { type: "pdf", page: 3 });

    const [createUrl, create] = fetchMock.mock.calls[0];
    expect(createUrl).toBe("http://api.test/api/v1/reading-sessions");
    expect(create.method).toBe("POST");
    expect(JSON.parse(create.body)).toEqual({ document_id: "d1" });
    const [patchUrl, patch] = fetchMock.mock.calls[1];
    expect(patchUrl).toBe("http://api.test/api/v1/reading-sessions/s1");
    expect(patch.method).toBe("PATCH");
    expect(JSON.parse(patch.body)).toEqual({ last_position: { type: "pdf", page: 3 } });
  });

  it("reading-position 응답을 위치로 해석하고, 없거나 모르는 모양이면 null이다", async () => {
    fetchMock.mockResolvedValueOnce(json({ last_position: { type: "web", segment_index: 4, offset_ratio: 0.25 } }));
    fetchMock.mockResolvedValueOnce(json({ last_position: null }));
    fetchMock.mockResolvedValueOnce(json({ last_position: { segment_index: 12 } }));

    expect(await getReadingPosition("d1")).toEqual({ type: "web", segment_index: 4, offset_ratio: 0.25 });
    expect(await getReadingPosition("d1")).toBeNull();
    expect(await getReadingPosition("d1")).toBeNull();
  });

  it("parseReadingPosition은 범위를 벗어난 값을 보정하거나 거른다", () => {
    expect(parseReadingPosition({ type: "web", segment_index: 1, offset_ratio: 3 })).toEqual({
      type: "web",
      segment_index: 1,
      offset_ratio: 1,
    });
    expect(parseReadingPosition({ type: "pdf", page: 0 })).toBeNull();
    expect(parseReadingPosition({ type: "pdf", page: 2.5 })).toBeNull();
    expect(parseReadingPosition("x")).toBeNull();
  });
});
