import type { VocabularyContext, VocabularyDetail, VocabularyRead } from "@/lib/api/vocabulary";

export const word = (overrides: Partial<VocabularyRead> = {}): VocabularyRead => ({
  id: "v1",
  term: "ephemeral",
  lemma: "ephemeral",
  part_of_speech: "형용사",
  dictionary_definition: "lasting for a very short time",
  etymology: "그리스어 ephemeros에서 왔다.",
  etymology_uncertain: false,
  related_words: [{ word: "ephemera", relation: "명사형" }],
  example_sentences: [
    { category: "general", sentence: "Fame is ephemeral.", translation: "명성은 덧없다." },
    { category: "academic", sentence: "Ephemeral data are discarded.", translation: "일시적 데이터는 버려진다." },
  ],
  note: "시험에 자주 나옴",
  status: "NEW",
  review_step: 0,
  next_review_at: "2026-12-14T00:00:00Z",
  context_count: 1,
  ai_generated: true,
  created_at: "2026-12-13T00:00:00Z",
  ...overrides,
});

export const context = (overrides: Partial<VocabularyContext> = {}): VocabularyContext => ({
  id: "c1",
  document_id: "d1",
  segment_id: "s1",
  start_offset: 3,
  end_offset: 12,
  original_sentence: "An ephemeral joy passed by.",
  contextual_meaning: "덧없는",
  created_at: "2026-12-13T00:00:00Z",
  ...overrides,
});

export const detail = (overrides: Partial<VocabularyDetail> = {}): VocabularyDetail => ({
  ...word(),
  contexts: [context()],
  ...overrides,
});
