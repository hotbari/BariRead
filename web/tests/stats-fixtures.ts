import type { StatsSummary } from "@/lib/api/stats";

export const stats = (overrides: Partial<StatsSummary> = {}): StatsSummary => ({
  as_of: "2026-12-14T03:00:00Z",
  vocabulary: { total: 20, by_status: { NEW: 10, LEARNING: 6, MASTERED: 4 } },
  reviews_this_week: {
    week_start: "2026-12-14T00:00:00Z",
    week_end: "2026-12-21T00:00:00Z",
    review_count: 8,
    success_count: 6,
    success_rate: 0.75,
  },
  reading: { documents_read: 3, session_count: 11 },
  frequently_missed: [
    { vocabulary_id: "v1", term: "ephemeral", again_count: 5 },
    { vocabulary_id: "v2", term: "ubiquitous", again_count: 2 },
  ],
  ...overrides,
});

/** 저장 단어도 복습도 없는 새 사용자의 통계. 성공률은 null이다. */
export const emptyStats = (): StatsSummary =>
  stats({
    vocabulary: { total: 0, by_status: { NEW: 0, LEARNING: 0, MASTERED: 0 } },
    reviews_this_week: {
      week_start: "2026-12-14T00:00:00Z",
      week_end: "2026-12-21T00:00:00Z",
      review_count: 0,
      success_count: 0,
      success_rate: null,
    },
    reading: { documents_read: 0, session_count: 0 },
    frequently_missed: [],
  });
