import type { VocabularyStatus } from "@/lib/api/vocabulary";

export const VOCABULARY_STATUS_LABELS: Record<VocabularyStatus, string> = {
  NEW: "신규",
  LEARNING: "학습 중",
  MASTERED: "숙달",
};
