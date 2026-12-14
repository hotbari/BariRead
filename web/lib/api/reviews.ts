import { ApiError, apiFetch } from "@/lib/api/client";
import type { VocabularyDetail, VocabularyRead } from "@/lib/api/vocabulary";

export type ReviewRating = "AGAIN" | "HARD" | "GOOD" | "EASY";

export interface ReviewQueue {
  /** 복습 시각이 오래된 순으로 최대 `daily_limit - done_today`개 */
  items: VocabularyDetail[];
  /** 복습 시각이 지난 본인 단어 전체 수(하루 한도와 무관) */
  total_due: number;
  /** 하루 복습 목표(UTC 하루 누적) */
  daily_limit: number;
  /** 오늘(UTC) 평가한 수 */
  done_today: number;
  /** `done_today`가 `daily_limit`에 닿았는지 */
  limit_reached: boolean;
}

export interface ReviewRead {
  id: string;
  vocabulary_id: string;
  rating: ReviewRating;
  reviewed_at: string;
  next_review_at: string;
  interval_days: number;
}

export interface ReviewResult {
  review: ReviewRead;
  vocabulary: VocabularyRead;
}

interface RequestOptions {
  signal?: AbortSignal;
}

export function getTodayReviews({ signal }: RequestOptions = {}): Promise<ReviewQueue> {
  return apiFetch<ReviewQueue>("/reviews/today", { signal });
}

export function recordReview(vocabularyId: string, rating: ReviewRating): Promise<ReviewResult> {
  return apiFetch<ReviewResult>("/reviews", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ vocabulary_id: vocabularyId, rating }),
  }).catch((error: unknown) => {
    if (error instanceof ApiError && error.status === 409) throw new ReviewNotDueError(error.body);
    if (error instanceof ApiError && error.status === 404) throw new ReviewWordMissingError(error.body);
    throw error;
  });
}

/** 409: 아직 복습 시각 전인 단어. 이미 평가한 카드를 다시 평가해도 이 응답이며 일정은 바뀌지 않는다. */
export class ReviewNotDueError extends ApiError {
  constructor(body: unknown) {
    super(409, "이미 복습한 카드입니다.", body);
    this.name = "ReviewNotDueError";
  }
}

/** 404: 단어가 없거나 그 사이에 삭제됨 */
export class ReviewWordMissingError extends ApiError {
  constructor(body: unknown) {
    super(404, "삭제되었거나 찾을 수 없는 단어입니다.", body);
    this.name = "ReviewWordMissingError";
  }
}
