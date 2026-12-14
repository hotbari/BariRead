import { apiFetch } from "@/lib/api/client";
import type { VocabularyStatus } from "@/lib/api/vocabulary";

export interface MissedWord {
  vocabulary_id: string;
  /** 저장한 단어(표면형) */
  term: string;
  /** 지금까지 받은 AGAIN(다시) 평가 수 */
  again_count: number;
}

/** 본인 학습 통계. 기록된 활동만 센다(영어 수준을 진단하지 않는다). */
export interface StatsSummary {
  /** 집계 기준 시각(UTC, ISO 8601) */
  as_of: string;
  vocabulary: {
    total: number;
    by_status: Record<VocabularyStatus, number>;
  };
  reviews_this_week: {
    /** 이번 주 시작(UTC 월요일 00:00, 포함) */
    week_start: string;
    /** 다음 주 시작(UTC 월요일 00:00, 포함하지 않음) */
    week_end: string;
    review_count: number;
    /** 성공(GOOD·EASY) 평가 수 */
    success_count: number;
    /** 0~1. 이번 주 평가가 없으면 null */
    success_rate: number | null;
  };
  reading: {
    /** 독서 세션을 연 서로 다른 문서 수 */
    documents_read: number;
    session_count: number;
  };
  /** AGAIN 횟수가 많은 순 */
  frequently_missed: MissedWord[];
}

interface RequestOptions {
  signal?: AbortSignal;
}

export function getStatsSummary({ signal }: RequestOptions = {}): Promise<StatsSummary> {
  return apiFetch<StatsSummary>("/stats/summary", { signal });
}
