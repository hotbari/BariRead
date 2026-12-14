import { ApiError, apiFetch } from "@/lib/api/client";
import type { SelectionRequest, WordAnalysis } from "@/lib/api/ai";

export type VocabularyStatus = "NEW" | "LEARNING" | "MASTERED";
export type SaveOutcome = "CREATED" | "CONTEXT_ADDED" | "ALREADY_SAVED";

export interface RelatedWord {
  word: string;
  relation: string;
}

export interface ExampleSentence {
  category: "general" | "academic";
  sentence: string;
  translation: string;
}

/** 단어장 목록의 한 항목(문맥 목록 없음) */
export interface VocabularyRead {
  id: string;
  term: string;
  lemma: string;
  part_of_speech: string | null;
  dictionary_definition: string | null;
  etymology: string | null;
  etymology_uncertain: boolean;
  related_words: RelatedWord[];
  example_sentences: ExampleSentence[];
  note: string | null;
  status: VocabularyStatus;
  review_step: number;
  next_review_at: string;
  context_count: number;
  ai_generated: boolean;
  created_at: string;
}

/** 단어가 저장된 문맥. 오프셋은 코드 포인트 기준이다(`lib/text-offsets.ts`). */
export interface VocabularyContext {
  id: string;
  document_id: string;
  segment_id: string | null;
  start_offset: number | null;
  end_offset: number | null;
  original_sentence: string;
  contextual_meaning: string | null;
  created_at: string;
}

export interface VocabularyDetail extends VocabularyRead {
  contexts: VocabularyContext[];
}

export interface VocabularyPage {
  items: VocabularyRead[];
  total: number;
}

export interface VocabularySaveResult {
  outcome: SaveOutcome;
  context_id: string;
  vocabulary: VocabularyDetail;
}

export interface VocabularyListParams {
  status?: VocabularyStatus;
  q?: string;
  limit?: number;
  offset?: number;
}

interface RequestOptions {
  signal?: AbortSignal;
}

/**
 * 분석을 요청했던 선택(`selection`)과 그 결과(`analysis`)를 저장 요청 본문으로 옮긴다.
 * 오프셋은 분석 요청에 쓴 값 그대로다(이미 코드 포인트 기준). 문맥 문장은 서버가 세그먼트 원문에서 만든다.
 */
export function toSaveRequest(selection: SelectionRequest, analysis: WordAnalysis) {
  return {
    document_id: selection.document_id,
    segment_id: selection.segment_id,
    selected_text: selection.selected_text,
    start_offset: selection.start_offset,
    end_offset: selection.end_offset,
    lemma: analysis.lemma,
    part_of_speech: analysis.part_of_speech,
    contextual_meaning: analysis.contextual_meaning,
    dictionary_definition: analysis.dictionary_definition,
    etymology: analysis.etymology,
    etymology_uncertain: analysis.etymology_uncertain,
    related_words: analysis.related_words,
    example_sentences: analysis.example_sentences,
  };
}

export function saveWord(
  selection: SelectionRequest,
  analysis: WordAnalysis,
  { signal }: RequestOptions = {},
): Promise<VocabularySaveResult> {
  return apiFetch<VocabularySaveResult>("/vocabulary", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(toSaveRequest(selection, analysis)),
    signal,
  }).catch((error: unknown) => {
    throw toVocabularyError(error);
  });
}

export function listVocabulary(params: VocabularyListParams = {}, { signal }: RequestOptions = {}): Promise<VocabularyPage> {
  const query = new URLSearchParams();
  if (params.status) query.set("status", params.status);
  if (params.q) query.set("q", params.q);
  if (params.limit !== undefined) query.set("limit", String(params.limit));
  if (params.offset !== undefined) query.set("offset", String(params.offset));
  const suffix = query.size > 0 ? `?${query}` : "";
  return apiFetch<VocabularyPage>(`/vocabulary${suffix}`, { signal });
}

export function getVocabulary(id: string, { signal }: RequestOptions = {}): Promise<VocabularyDetail> {
  return apiFetch<VocabularyDetail>(`/vocabulary/${id}`, { signal });
}

/** 단어 전체(저장한 모든 문맥과 복습 기록 포함)를 지운다. */
export function deleteVocabulary(id: string): Promise<void> {
  return apiFetch<void>(`/vocabulary/${id}`, { method: "DELETE" });
}

/** 단어의 메모만 바꾼다. null이면 메모를 지운다. */
export function updateVocabularyNote(id: string, note: string | null): Promise<VocabularyDetail> {
  return apiFetch<VocabularyDetail>(`/vocabulary/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ note }),
  });
}

/** 문맥 하나를 지운다. 마지막 문맥이어도 단어는 남는다. */
export function deleteVocabularyContext(id: string, contextId: string): Promise<void> {
  return apiFetch<void>(`/vocabulary/${id}/contexts/${contextId}`, { method: "DELETE" });
}

// --- 오류 -------------------------------------------------------------------------------

/** 404: 문서·문단이 없거나 본인 것이 아님(저장), 또는 이미 삭제된 단어(상세·삭제) */
export class VocabularyNotFoundError extends ApiError {
  constructor(body: unknown) {
    super(404, "문서나 단어를 찾을 수 없습니다. 화면을 새로 고쳐 주세요.", body);
    this.name = "VocabularyNotFoundError";
  }
}

/** 409: 본문 처리가 끝나지 않은 문서이거나 저장하는 사이에 단어가 삭제됨 */
export class SaveConflictError extends ApiError {
  constructor(body: unknown) {
    super(409, "본문 처리가 끝나지 않은 문서이거나 저장하는 사이 단어가 삭제되었습니다. 잠시 뒤 다시 시도해 주세요.", body);
    this.name = "SaveConflictError";
  }
}

/** 413: 저장할 내용이 글자 수 상한보다 김 */
export class SaveTooLongError extends ApiError {
  constructor(body: unknown) {
    super(413, "저장할 내용이 너무 깁니다. 더 짧게 선택해 주세요.", body);
    this.name = "SaveTooLongError";
  }
}

/** 422: 선택한 글이 서버의 세그먼트 해당 위치 글과 다르거나 값이 올바르지 않음 */
export class SaveInvalidError extends ApiError {
  constructor(body: unknown) {
    super(422, "선택한 글이 본문과 맞지 않아 저장하지 못했습니다. 다시 선택해 주세요.", body);
    this.name = "SaveInvalidError";
  }
}

function toVocabularyError(error: unknown): unknown {
  if (!(error instanceof ApiError)) return error;
  switch (error.status) {
    case 404:
      return new VocabularyNotFoundError(error.body);
    case 409:
      return new SaveConflictError(error.body);
    case 413:
      return new SaveTooLongError(error.body);
    case 422:
      return new SaveInvalidError(error.body);
  }
  return error;
}

export interface SaveErrorView {
  message: string;
  /** "다시 시도" 버튼을 보여 줄지 */
  retryable: boolean;
}

/** 저장 실패를 화면 문구로 바꾼다. 같은 선택으로 다시 보내도 같은 413·422·404는 재시도를 권하지 않는다. */
export function describeSaveError(error: unknown): SaveErrorView {
  if (error instanceof SaveConflictError) return { message: error.message, retryable: true };
  if (error instanceof VocabularyNotFoundError || error instanceof SaveTooLongError || error instanceof SaveInvalidError) {
    return { message: error.message, retryable: false };
  }
  return { message: "단어를 저장하지 못했습니다. 잠시 뒤 다시 시도해 주세요.", retryable: true };
}

/** 단어장 목록·상세·삭제·메모 수정 실패 문구. 404는 이미 지운 단어, 413은 상한을 넘은 메모다. */
export function describeVocabularyError(error: unknown): string {
  if (error instanceof ApiError && error.status === 404) return "이미 삭제되었거나 찾을 수 없는 단어입니다.";
  if (error instanceof ApiError && error.status === 413) return "메모가 너무 깁니다. 더 짧게 줄여 주세요.";
  return "요청을 처리하지 못했습니다. 잠시 뒤 다시 시도해 주세요.";
}
