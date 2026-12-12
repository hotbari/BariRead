import { postAiJson, toAiError, type SelectionRequest } from "@/lib/api/ai";
import { apiFetch } from "@/lib/api/client";

export interface TermNote {
  term: string;
  translation: string;
  explanation: string;
}

/** 저장된 번역. 원문(`source_text`)과 번역문(`translated_text`)을 함께 담는다. */
export interface TranslationRead {
  id: string;
  document_id: string | null;
  segment_id: string | null;
  source_text: string;
  translated_text: string;
  source_language: string;
  target_language: string;
  terms: TermNote[];
  context: unknown;
  model: string;
  ai_generated: boolean;
  created_at: string;
}

export interface TranslationResult extends TranslationRead {
  cached: boolean;
}

export interface TranslationPage {
  items: TranslationRead[];
  total: number;
}

export type FullTranslationState = "NOT_STARTED" | "RUNNING" | "STALLED" | "PAUSED" | "COMPLETED";
export type SegmentTranslationStatus = "PENDING" | "DONE" | "FAILED";

export interface SegmentTranslationState {
  segment_id: string;
  segment_index: number;
  status: SegmentTranslationStatus;
  failure_code: string | null;
}

export interface FullTranslationStatus {
  document_id: string;
  status: FullTranslationState;
  target_language: string | null;
  /** PAUSED의 사유. `AI_DAILY_LIMIT`이면 `resets_at` 이후에 같은 요청으로 이어서 번역한다. */
  stop_code: string | null;
  resets_at: string | null;
  total: number;
  done: number;
  failed: number;
  pending: number;
  next_segment_index: number | null;
  segments: SegmentTranslationState[];
}

export interface FullTranslationRequest {
  document_id: string;
  target_language?: string;
  /** true면 실패(FAILED) 문단만 다시 번역한다. `segment_ids`와 함께 쓸 수 없다. */
  retry_failed?: boolean;
  /** 이 세그먼트들만 번역한다(DONE은 건너뜀) */
  segment_ids?: string[];
}

/** 선택 영역 번역(문단 선택 포함). 원문과 번역문을 함께 돌려준다. */
export function translateSelection(
  request: SelectionRequest,
  options?: { signal?: AbortSignal },
): Promise<TranslationResult> {
  return postAiJson<TranslationResult>("/translations", request, options);
}

export function listTranslations(
  filter: { document_id?: string; segment_id?: string; limit?: number; offset?: number } = {},
): Promise<TranslationPage> {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(filter)) {
    if (value !== undefined) query.set(key, String(value));
  }
  const suffix = query.size ? `?${query}` : "";
  return apiFetch<TranslationPage>(`/translations${suffix}`);
}

/** 문단 단위 전체 번역을 요청한다(202). 실제 번역은 서버에서 이어지며 `getFullTranslation`으로 진행을 읽는다. */
export function startFullTranslation(request: FullTranslationRequest): Promise<FullTranslationStatus> {
  return postAiJson<FullTranslationStatus>("/translations/full", request);
}

export function getFullTranslation(documentId: string): Promise<FullTranslationStatus> {
  return apiFetch<FullTranslationStatus>(`/translations/full/${documentId}`).catch((error: unknown) => {
    throw toAiError(error);
  });
}
