import { ApiError, apiFetch, apiRequest } from "@/lib/api/client";

export type DocumentType = "PDF" | "WEB";
export type DocumentStatus = "UPLOADED" | "PROCESSING" | "READY" | "FAILED";

export interface DocumentRead {
  id: string;
  title: string;
  author: string | null;
  source_url: string | null;
  document_type: DocumentType;
  source_language: string | null;
  status: DocumentStatus;
  created_at: string;
  /** FAILED일 때 실패 사유 코드(백엔드 `app.extraction.FailureCode`). 그 밖의 상태에서는 null */
  failure_code?: string | null;
  failure_message?: string | null;
}

export interface DocumentMeta {
  title?: string;
  author?: string;
}

export interface SegmentRead {
  id: string;
  segment_index: number;
  page_number: number | null;
  original_text: string;
  translation: string | null;
  start_offset: number | null;
  end_offset: number | null;
  /** 문단 글자 대부분이 굵게·기울임인가(PDF만 채운다). 번역문도 같은 서식으로 보여 준다. */
  bold?: boolean;
  italic?: boolean;
}

export interface SegmentPage {
  items: SegmentRead[];
  total: number;
}

/** 409: 같은 파일·URL을 이미 등록함. 기존 문서 id를 담는다. */
export class DuplicateDocumentError extends ApiError {
  constructor(
    public readonly documentId: string,
    body: unknown,
  ) {
    super(409, "이미 등록한 문서입니다", body);
    this.name = "DuplicateDocumentError";
  }
}

/** 413: 파일이 서버의 최대 크기를 넘음 */
export class FileTooLargeError extends ApiError {
  constructor(body: unknown) {
    super(413, "파일이 너무 큽니다", body);
    this.name = "FileTooLargeError";
  }
}

/** 415: PDF가 아니거나 지원하지 않는 형식 */
export class UnsupportedDocumentError extends ApiError {
  constructor(body: unknown) {
    super(415, "지원하지 않는 형식입니다", body);
    this.name = "UnsupportedDocumentError";
  }
}

function toCreateError(error: unknown): unknown {
  if (!(error instanceof ApiError)) return error;
  if (error.status === 409) {
    const id = (error.body as { document_id?: unknown } | undefined)?.document_id;
    if (typeof id === "string") return new DuplicateDocumentError(id, error.body);
  }
  if (error.status === 413) return new FileTooLargeError(error.body);
  if (error.status === 415) return new UnsupportedDocumentError(error.body);
  return error;
}

async function postDocument(init: RequestInit): Promise<DocumentRead> {
  try {
    return await apiFetch<DocumentRead>("/documents", { method: "POST", ...init });
  } catch (error) {
    throw toCreateError(error);
  }
}

/** PDF 업로드(multipart/form-data). Content-Type은 브라우저가 경계값과 함께 채운다. */
export function createPdfDocument(file: File, meta: DocumentMeta = {}): Promise<DocumentRead> {
  const form = new FormData();
  form.append("file", file);
  if (meta.title) form.append("title", meta.title);
  if (meta.author) form.append("author", meta.author);
  return postDocument({ body: form });
}

/** 웹 아티클 URL 등록(application/json) */
export function createWebDocument(url: string, meta: DocumentMeta = {}): Promise<DocumentRead> {
  return postDocument({
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url, ...meta }),
  });
}

export function listDocuments(): Promise<DocumentRead[]> {
  return apiFetch<DocumentRead[]>("/documents");
}

/** 최근에 읽은 문서(가장 최근에 읽기 시작한 순). */
export function listRecentDocuments(limit = 5): Promise<DocumentRead[]> {
  return apiFetch<DocumentRead[]>(`/documents/recent?limit=${limit}`);
}

export function getDocument(id: string): Promise<DocumentRead> {
  return apiFetch<DocumentRead>(`/documents/${id}`);
}

export function updateDocument(id: string, meta: DocumentMeta): Promise<DocumentRead> {
  return apiFetch<DocumentRead>(`/documents/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(meta),
  });
}

export function deleteDocument(id: string): Promise<void> {
  return apiFetch<void>(`/documents/${id}`, { method: "DELETE" });
}

export function listSegments(id: string, { limit = 100, offset = 0 } = {}): Promise<SegmentPage> {
  return apiFetch<SegmentPage>(`/documents/${id}/segments?limit=${limit}&offset=${offset}`);
}

/** PDF 원본 바이트 */
export async function fetchDocumentFile(id: string): Promise<ArrayBuffer> {
  const res = await apiRequest(`/documents/${id}/file`);
  return res.arrayBuffer();
}
