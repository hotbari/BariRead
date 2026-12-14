import type { SelectionRequest } from "@/lib/api/ai";
import { ApiError, apiFetch } from "@/lib/api/client";

export type AnnotationColor = "YELLOW" | "GREEN" | "BLUE" | "PINK";
export type AnnotationType = "HIGHLIGHT" | "NOTE";

/**
 * 하이라이트·메모 한 건. 오프셋은 세그먼트 `original_text` 안의 코드 포인트 기준이다(`lib/text-offsets.ts`).
 * 문서를 재처리해 세그먼트가 바뀌면 `segment_id`가 null이지만 선택 원문과 오프셋은 남는다.
 */
export interface AnnotationRead {
  id: string;
  document_id: string;
  segment_id: string | null;
  annotation_type: AnnotationType;
  selected_text: string | null;
  start_offset: number | null;
  end_offset: number | null;
  color: AnnotationColor | null;
  note: string | null;
  created_at: string;
}

export interface AnnotationPage {
  items: AnnotationRead[];
  total: number;
}

/** 보낸 필드만 바뀐다. `note`가 null·빈 문자열·공백뿐이면 메모를 지운다. */
export interface AnnotationUpdate {
  color?: AnnotationColor;
  note?: string | null;
}

interface RequestOptions {
  signal?: AbortSignal;
}

/** 서버 목록 요청의 `limit` 상한 */
const PAGE_SIZE = 500;

const JSON_HEADERS = { "Content-Type": "application/json" };

/** 선택한 글에 하이라이트(와 선택한 메모)를 저장한다. 색을 생략하면 서버가 YELLOW로 저장한다. */
export function createAnnotation(
  selection: SelectionRequest,
  { color, note }: { color?: AnnotationColor; note?: string | null } = {},
  { signal }: RequestOptions = {},
): Promise<AnnotationRead> {
  return apiFetch<AnnotationRead>("/annotations", {
    method: "POST",
    headers: JSON_HEADERS,
    body: JSON.stringify({ ...selection, ...(color && { color }), ...(note != null && { note }) }),
    signal,
  }).catch(rethrowAsAnnotationError);
}

/** 문서의 주석을 읽는 순서로 최대 500개씩 끝까지 받는다. */
export async function listAnnotations(documentId: string, { signal }: RequestOptions = {}): Promise<AnnotationRead[]> {
  const loaded: AnnotationRead[] = [];
  for (;;) {
    const query = new URLSearchParams({ document_id: documentId, limit: String(PAGE_SIZE), offset: String(loaded.length) });
    const page = await apiFetch<AnnotationPage>(`/annotations?${query}`, { signal });
    loaded.push(...page.items);
    if (page.items.length === 0 || loaded.length >= page.total) return loaded;
  }
}

export function updateAnnotation(id: string, patch: AnnotationUpdate): Promise<AnnotationRead> {
  return apiFetch<AnnotationRead>(`/annotations/${id}`, {
    method: "PATCH",
    headers: JSON_HEADERS,
    body: JSON.stringify(patch),
  }).catch(rethrowAsAnnotationError);
}

export function deleteAnnotation(id: string): Promise<void> {
  return apiFetch<void>(`/annotations/${id}`, { method: "DELETE" }).catch(rethrowAsAnnotationError);
}

// --- 오류 -------------------------------------------------------------------------------

/** 404: 문서·문단·주석이 없거나 본인 것이 아님(이미 지운 주석 포함) */
export class AnnotationNotFoundError extends ApiError {
  constructor(body: unknown) {
    super(404, "문서나 메모를 찾을 수 없습니다. 화면을 새로 고쳐 주세요.", body);
    this.name = "AnnotationNotFoundError";
  }
}

/** 413: 선택한 글이나 메모가 글자 수 상한보다 김 */
export class AnnotationTooLongError extends ApiError {
  constructor(body: unknown) {
    super(413, "선택한 글이나 메모가 너무 깁니다. 더 짧게 줄여 주세요.", body);
    this.name = "AnnotationTooLongError";
  }
}

/** 422: 공백만 선택했거나 선택한 글이 서버의 세그먼트 해당 위치 글과 다름 */
export class AnnotationInvalidError extends ApiError {
  constructor(body: unknown) {
    super(422, "선택한 글이 본문과 맞지 않아 저장하지 못했습니다. 다시 선택해 주세요.", body);
    this.name = "AnnotationInvalidError";
  }
}

function rethrowAsAnnotationError(error: unknown): never {
  if (error instanceof ApiError) {
    if (error.status === 404) throw new AnnotationNotFoundError(error.body);
    if (error.status === 413) throw new AnnotationTooLongError(error.body);
    if (error.status === 422) throw new AnnotationInvalidError(error.body);
  }
  throw error;
}

/** 주석 요청 실패를 화면 문구로 바꾼다. 서버가 답하지 못한 경우(네트워크 오류 포함)는 다시 시도를 권한다. */
export function describeAnnotationError(error: unknown): string {
  if (
    error instanceof AnnotationNotFoundError ||
    error instanceof AnnotationTooLongError ||
    error instanceof AnnotationInvalidError
  ) {
    return error.message;
  }
  if (error instanceof ApiError) return "요청을 처리하지 못했습니다. 잠시 뒤 다시 시도해 주세요.";
  return "서버에 연결하지 못했습니다. 네트워크 연결을 확인하고 다시 시도해 주세요.";
}
