import { ApiError, apiFetch } from "@/lib/api/client";

/** 분석·번역 요청 본문. 오프셋은 세그먼트 `original_text`의 코드 포인트 기준이다(`lib/text-offsets.ts`). */
export interface SelectionRequest {
  document_id: string;
  segment_id: string;
  selected_text: string;
  start_offset: number;
  end_offset: number;
  target_language?: string;
}

/** 분석에 쓴 문맥. 서버가 선택한 세그먼트와 앞뒤 세그먼트에서 만든다. */
export interface AnalysisContext {
  previous_sentence: string | null;
  sentence: string;
  next_sentence: string | null;
}

export interface WordAnalysis {
  lemma: string;
  part_of_speech: string;
  contextual_meaning: string;
  dictionary_definition: string;
  etymology: string | null;
  etymology_uncertain: boolean;
  related_words: { word: string; relation: string }[];
  example_sentences: { category: "general" | "academic"; sentence: string; translation: string }[];
  similar_words: { word: string; difference: string }[];
  selected_text: string;
  context: AnalysisContext;
  ai_generated: boolean;
  cached: boolean;
  model: string;
}

export interface SentenceAnalysis {
  translation: string;
  structure: string;
  key_grammar: { point: string; explanation: string }[];
  key_vocabulary: { term: string; meaning: string }[];
  contextual_meaning: string;
  similar_expressions: { expression: string; explanation: string }[];
  selected_text: string;
  context: AnalysisContext;
  ai_generated: boolean;
  cached: boolean;
  model: string;
}

/** 저장한 단어와 그 문맥을 참고해 AI가 만든 새 예문 */
export interface PersonalizedExamples {
  vocabulary_id: string;
  /** 저장한 단어(표면형) */
  term: string;
  lemma: string;
  examples: { sentence: string; translation: string }[];
  /** 참고한 저장 문맥 수(최근 것부터 최대 3개, 없으면 0) */
  contexts_used: number;
  /** 항상 true */
  ai_generated: boolean;
  cached: boolean;
  model: string;
}

export interface AiUsage {
  day: string;
  request_count: number;
  request_limit: number;
  remaining: number;
  cache_hits: number;
  input_tokens: number;
  output_tokens: number;
  /** 한도가 초기화되는 시각(다음 UTC 자정, ISO 8601) */
  resets_at: string;
}

interface RequestOptions {
  signal?: AbortSignal;
}

/** 본문을 JSON으로 POST하고, 실패는 `toAiError`로 코드별 오류 클래스로 바꿔 던진다. */
export function postAiJson<T>(path: string, body: unknown, { signal }: RequestOptions = {}): Promise<T> {
  return apiFetch<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  }).catch((error: unknown) => {
    throw toAiError(error);
  });
}

export function analyzeWord(request: SelectionRequest, options?: RequestOptions): Promise<WordAnalysis> {
  return postAiJson<WordAnalysis>("/ai/word-analysis", request, options);
}

export function analyzeSentence(request: SelectionRequest, options?: RequestOptions): Promise<SentenceAnalysis> {
  return postAiJson<SentenceAnalysis>("/ai/sentence-analysis", request, options);
}

/** 본인이 저장한 단어(`vocabularyId`)로 예문을 만든다. 없거나 남의 단어면 `PersonalizedWordNotFoundError`. */
export function createPersonalizedExamples(vocabularyId: string, options?: RequestOptions): Promise<PersonalizedExamples> {
  return postAiJson<PersonalizedExamples>("/ai/personalized-examples", { vocabulary_id: vocabularyId }, options).catch(
    (error: unknown) => {
      if (error instanceof SelectionNotFoundError) throw new PersonalizedWordNotFoundError(error.body);
      // 기존 거부 문구는 "선택 영역"을 가리키므로 단어 예문에 맞게 바꾼다.
      if (error instanceof AiRefusedError) {
        throw new AiError(422, "AI_REFUSED", "AI가 이 단어의 예문 생성을 거부했습니다.", error.retryable, error.body);
      }
      throw error;
    },
  );
}

export function getAiUsage(): Promise<AiUsage> {
  return apiFetch<AiUsage>("/ai/usage");
}

// --- 오류 -------------------------------------------------------------------------------

type AiErrorCode =
  | "AI_REFUSED"
  | "AI_INVALID_RESPONSE"
  | "AI_UNAVAILABLE"
  | "AI_TIMEOUT"
  | "AI_PROVIDER_ERROR"
  | "AI_BUSY"
  | "AI_DAILY_LIMIT";

/** AI 호출 오류(응답 본문의 `code`로 구분). `message`는 사용자에게 보여 줄 한국어 문구다. */
export class AiError extends ApiError {
  constructor(
    status: number,
    public readonly code: AiErrorCode,
    message: string,
    /** 같은 요청을 잠시 뒤 다시 보내 볼 만한지(서버의 `retryable`) */
    public readonly retryable: boolean,
    body?: unknown,
    retryAfter?: number,
  ) {
    super(status, message, body, retryAfter);
    this.name = "AiError";
  }
}

/** 422 AI_REFUSED: AI가 이 선택의 분석을 거부함. 같은 선택으로는 다시 시도해도 같다. */
export class AiRefusedError extends AiError {
  constructor(body: unknown, retryable: boolean) {
    super(422, "AI_REFUSED", "AI가 이 선택 영역의 분석을 거부했습니다. 다른 부분을 선택해 주세요.", retryable, body);
    this.name = "AiRefusedError";
  }
}

/** 502 AI_INVALID_RESPONSE: AI 응답이 검증을 통과하지 못함 */
export class AiInvalidResponseError extends AiError {
  constructor(body: unknown, retryable: boolean) {
    super(502, "AI_INVALID_RESPONSE", "AI 응답을 확인하지 못했습니다. 다시 시도해 주세요.", retryable, body);
    this.name = "AiInvalidResponseError";
  }
}

/** 503 AI_UNAVAILABLE: AI 공급자 일시 오류 */
export class AiUnavailableError extends AiError {
  constructor(body: unknown, retryable: boolean, retryAfter?: number) {
    super(503, "AI_UNAVAILABLE", "AI 서비스를 일시적으로 사용할 수 없습니다. 잠시 뒤 다시 시도해 주세요.", retryable, body, retryAfter);
    this.name = "AiUnavailableError";
  }
}

/** 504 AI_TIMEOUT: AI 응답 시간 초과 */
export class AiTimeoutError extends AiError {
  constructor(body: unknown, retryable: boolean) {
    super(504, "AI_TIMEOUT", "AI 응답이 늦어지고 있습니다. 다시 시도해 주세요.", retryable, body);
    this.name = "AiTimeoutError";
  }
}

/** 502 AI_PROVIDER_ERROR: 공급자 설정 오류 */
export class AiProviderError extends AiError {
  constructor(body: unknown, retryable: boolean) {
    super(502, "AI_PROVIDER_ERROR", "AI 서비스 설정에 문제가 있습니다. 계속되면 관리자에게 문의해 주세요.", retryable, body);
    this.name = "AiProviderError";
  }
}

/** 503 AI_BUSY: 동시 AI 호출 상한 초과 */
export class AiBusyError extends AiError {
  constructor(body: unknown, retryable: boolean, retryAfter?: number) {
    super(503, "AI_BUSY", "지금 AI 요청이 몰려 있습니다. 잠시 뒤 다시 시도해 주세요.", retryable, body, retryAfter);
    this.name = "AiBusyError";
  }
}

/** 429: 오늘의 AI 호출 한도 초과. `resetsAt`(ISO 8601)에 초기화된다. */
export class AiDailyLimitError extends AiError {
  constructor(
    public readonly resetsAt: string | null,
    body: unknown,
    retryAfter?: number,
  ) {
    super(429, "AI_DAILY_LIMIT", "오늘의 AI 사용 한도를 모두 썼습니다.", false, body, retryAfter);
    this.name = "AiDailyLimitError";
  }
}

/** 404: 문서나 세그먼트가 없거나 본인 것이 아님 */
export class SelectionNotFoundError extends ApiError {
  constructor(body: unknown) {
    super(404, "문서나 선택한 문단을 찾을 수 없습니다. 화면을 새로 고쳐 주세요.", body);
    this.name = "SelectionNotFoundError";
  }
}

/** 404: 저장한 단어가 없거나 본인 것이 아님(그 사이 삭제됨 포함) */
export class PersonalizedWordNotFoundError extends ApiError {
  constructor(body: unknown) {
    super(404, "저장한 단어를 찾을 수 없습니다. 이미 삭제되었을 수 있습니다.", body);
    this.name = "PersonalizedWordNotFoundError";
  }
}

/** 409: 본문 처리가 끝나지 않은(READY가 아닌) 문서 */
export class DocumentNotReadyError extends ApiError {
  constructor(body: unknown) {
    super(409, "본문 처리가 끝나지 않은 문서는 분석할 수 없습니다.", body);
    this.name = "DocumentNotReadyError";
  }
}

/** 413: 선택한 글이 글자 수 상한보다 김 */
export class SelectionTooLongError extends ApiError {
  constructor(body: unknown) {
    super(413, "선택한 글이 너무 깁니다. 더 짧게 선택해 주세요.", body);
    this.name = "SelectionTooLongError";
  }
}

/** 422(AI 오류 코드 없음): 선택한 글이 서버의 세그먼트 해당 위치 글과 다름 */
export class SelectionMismatchError extends ApiError {
  constructor(body: unknown) {
    super(422, "선택한 글이 본문과 맞지 않습니다. 다시 선택해 주세요.", body);
    this.name = "SelectionMismatchError";
  }
}

const RETRYABLE_BY_DEFAULT = new Set<string>(["AI_INVALID_RESPONSE", "AI_UNAVAILABLE", "AI_TIMEOUT", "AI_BUSY"]);

/** `ApiError`를 상태 코드·`code`에 맞는 오류 클래스로 바꾼다. AI와 상관없는 오류는 그대로 돌려준다. */
export function toAiError(error: unknown): unknown {
  if (!(error instanceof ApiError)) return error;
  const body = error.body as { code?: unknown; retryable?: unknown; resets_at?: unknown } | undefined;
  const { status, retryAfter } = error;

  if (status === 429) {
    const resetsAt =
      typeof body?.resets_at === "string"
        ? body.resets_at
        : retryAfter === undefined
          ? null
          : new Date(Date.now() + retryAfter * 1000).toISOString();
    return new AiDailyLimitError(resetsAt, error.body, retryAfter);
  }

  const code = typeof body?.code === "string" ? body.code : undefined;
  const retryable = typeof body?.retryable === "boolean" ? body.retryable : RETRYABLE_BY_DEFAULT.has(code ?? "");
  switch (code) {
    case "AI_REFUSED":
      return new AiRefusedError(error.body, retryable);
    case "AI_INVALID_RESPONSE":
      return new AiInvalidResponseError(error.body, retryable);
    case "AI_UNAVAILABLE":
      return new AiUnavailableError(error.body, retryable, retryAfter);
    case "AI_TIMEOUT":
      return new AiTimeoutError(error.body, retryable);
    case "AI_PROVIDER_ERROR":
      return new AiProviderError(error.body, retryable);
    case "AI_BUSY":
      return new AiBusyError(error.body, retryable, retryAfter);
  }
  if (status === 404) return new SelectionNotFoundError(error.body);
  if (status === 409) return new DocumentNotReadyError(error.body);
  if (status === 413) return new SelectionTooLongError(error.body);
  if (status === 422) return new SelectionMismatchError(error.body);
  return error;
}

export interface AiErrorView {
  message: string;
  /** "다시 시도" 버튼을 보여 줄지 */
  retryable: boolean;
  /** 서버가 알려 준 대기 시간(초) */
  retryAfter?: number;
  /** 일일 한도 초과일 때 초기화 시각(ISO 8601) */
  resetsAt?: string | null;
  limitReached: boolean;
}

/** 화면에 보여 줄 오류 문구와 재시도 가능 여부. 알 수 없는 오류(네트워크 등)는 재시도할 수 있는 것으로 본다. */
export function describeAiError(error: unknown): AiErrorView {
  if (error instanceof AiDailyLimitError) {
    return { message: error.message, retryable: false, retryAfter: error.retryAfter, resetsAt: error.resetsAt, limitReached: true };
  }
  if (error instanceof AiError) {
    return { message: error.message, retryable: error.retryable, retryAfter: error.retryAfter, limitReached: false };
  }
  if (error instanceof ApiError && [404, 409, 413, 422].includes(error.status)) {
    return { message: error.message, retryable: false, limitReached: false };
  }
  return { message: "요청을 처리하지 못했습니다. 잠시 뒤 다시 시도해 주세요.", retryable: true, limitReached: false };
}
