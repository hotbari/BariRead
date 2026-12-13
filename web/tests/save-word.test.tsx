import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const saveWord = vi.hoisted(() => vi.fn());
const deleteVocabulary = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api/vocabulary", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/vocabulary")>()),
  saveWord,
  deleteVocabulary,
}));
vi.mock("@/lib/api/ai", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/ai")>()),
  getAiUsage: vi.fn().mockResolvedValue({ remaining: 17, request_limit: 20 }),
}));

import { AnalysisPanel } from "@/components/reader/analysis-panel";
import type { AnalysisState } from "@/hooks/use-analysis";
import type { WordAnalysis } from "@/lib/api/ai";
import { ApiError } from "@/lib/api/client";
import { SaveTooLongError, type SaveOutcome, type VocabularySaveResult } from "@/lib/api/vocabulary";
import type { SegmentSelection } from "@/lib/selection";
import { idleAnalysis } from "./reader-harness";

const selection = (text: string, segmentId = "s1"): SegmentSelection => ({
  segmentId,
  text,
  startOffset: 3,
  endOffset: 3 + text.length,
  kind: "word",
  clipped: false,
  tooLong: false,
});
const context = { previous_sentence: null, sentence: "An ephemeral joy.", next_sentence: null };
const analysis = (lemma: string): WordAnalysis => ({
  lemma,
  part_of_speech: "형용사",
  contextual_meaning: "덧없는",
  dictionary_definition: "lasting for a very short time",
  etymology: null,
  etymology_uncertain: false,
  related_words: [],
  example_sentences: [],
  similar_words: [],
  selected_text: lemma,
  context,
  ai_generated: true,
  cached: false,
  model: "m",
});
const wordState = (text: string, data = analysis(text), segmentId = "s1"): AnalysisState => ({
  phase: "success",
  target: { kind: "word", selection: selection(text, segmentId) },
  result: { kind: "word", data },
});
const saved = (outcome: SaveOutcome, id = "v1"): VocabularySaveResult =>
  ({ outcome, context_id: "c1", vocabulary: { id } }) as VocabularySaveResult;

const renderPanel = (state: AnalysisState) => render(<AnalysisPanel controller={idleAnalysis({ state })} documentId="d1" />);

beforeEach(() => {
  saveWord.mockReset();
  deleteVocabulary.mockReset();
});

describe("분석 패널의 단어 저장", () => {
  it("저장 버튼은 누를 때만 요청을 보내고, 분석을 요청했던 선택과 결과를 그대로 보낸다", async () => {
    saveWord.mockResolvedValue(saved("CREATED"));
    const data = analysis("ephemeral");
    renderPanel(wordState("ephemeral", data));

    expect(saveWord).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "단어장에 저장" }));

    expect(saveWord).toHaveBeenCalledTimes(1);
    expect(saveWord.mock.calls[0][0]).toEqual({
      document_id: "d1",
      segment_id: "s1",
      selected_text: "ephemeral",
      start_offset: 3,
      end_offset: 12,
    });
    expect(saveWord.mock.calls[0][1]).toBe(data);
  });

  it("문장 분석·번역 결과에는 저장 버튼이 없다", () => {
    const sentence = {
      phase: "success",
      target: { kind: "sentence", selection: selection("An ephemeral joy.") },
      result: {
        kind: "sentence",
        data: { translation: "t", structure: "s", key_grammar: [], key_vocabulary: [], contextual_meaning: "m", similar_expressions: [], selected_text: "x", context, ai_generated: true, cached: false, model: "m" },
      },
    } as AnalysisState;
    renderPanel(sentence);
    expect(screen.queryByRole("button", { name: "단어장에 저장" })).toBeNull();
  });

  it.each([
    ["CREATED", "단어장에 저장했습니다."],
    ["CONTEXT_ADDED", "이 문서의 문맥을 추가했습니다."],
    ["ALREADY_SAVED", "이미 저장된 단어입니다."],
  ] as const)("%s 결과를 구분해 보여 주고 버튼을 '저장됨'으로 바꾼다", async (outcome, message) => {
    saveWord.mockResolvedValue(saved(outcome, "v9"));
    renderPanel(wordState("ephemeral"));

    await userEvent.click(screen.getByRole("button", { name: "단어장에 저장" }));

    expect(screen.getByRole("status", { name: "" }).textContent).toContain(message);
    expect((screen.getByRole("button", { name: "저장됨" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "단어장에 저장" })).toBeNull();
    const link = screen.getByRole("link", { name: "단어장에서 보기" });
    expect(link.getAttribute("href")).toBe("/vocabulary/v9");
    expect(link.className).toContain("min-h-11");
  });

  it("요청 중에는 버튼이 비활성이라 중복 저장 요청을 보내지 않는다", async () => {
    let resolve!: (value: VocabularySaveResult) => void;
    saveWord.mockReturnValue(new Promise((r) => (resolve = r)));
    renderPanel(wordState("ephemeral"));

    await userEvent.click(screen.getByRole("button", { name: "단어장에 저장" }));
    const busy = screen.getByRole("button", { name: "저장하는 중…" }) as HTMLButtonElement;
    expect(busy.disabled).toBe(true);
    await userEvent.click(busy);
    expect(saveWord).toHaveBeenCalledTimes(1);

    await act(async () => resolve(saved("CREATED")));
    expect(screen.getByRole("button", { name: "저장됨" })).toBeTruthy();
  });

  it("413은 글이 너무 길다고 알리고 재시도를 권하지 않는다", async () => {
    saveWord.mockRejectedValue(new SaveTooLongError(undefined));
    renderPanel(wordState("ephemeral"));

    await userEvent.click(screen.getByRole("button", { name: "단어장에 저장" }));

    expect(screen.getByRole("alert").textContent).toContain("너무 깁니다");
    expect(screen.queryByRole("button", { name: "다시 저장" })).toBeNull();
  });

  it("네트워크 오류는 알리고 '다시 저장'으로 다시 보낼 수 있다", async () => {
    saveWord.mockRejectedValueOnce(new TypeError("Failed to fetch")).mockResolvedValueOnce(saved("CREATED"));
    renderPanel(wordState("ephemeral"));

    await userEvent.click(screen.getByRole("button", { name: "단어장에 저장" }));
    expect(screen.getByRole("alert").textContent).toContain("저장하지 못했습니다");
    await userEvent.click(screen.getByRole("button", { name: "다시 저장" }));

    expect(saveWord).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("button", { name: "저장됨" })).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("그 밖의 API 오류도 일반 문구로 보여 준다", async () => {
    saveWord.mockRejectedValue(new ApiError(500, "x"));
    renderPanel(wordState("ephemeral"));
    await userEvent.click(screen.getByRole("button", { name: "단어장에 저장" }));
    expect(screen.getByRole("alert").textContent).toContain("저장하지 못했습니다");
  });

  it("요청 중 다른 단어의 분석 결과가 오면 이전 저장 응답이 새 패널에 섞이지 않는다", async () => {
    let resolve!: (value: VocabularySaveResult) => void;
    saveWord.mockReturnValue(new Promise((r) => (resolve = r)));
    const { rerender } = renderPanel(wordState("ephemeral"));
    await userEvent.click(screen.getByRole("button", { name: "단어장에 저장" }));
    const firstSignal = saveWord.mock.calls[0][2].signal as AbortSignal;

    rerender(<AnalysisPanel controller={idleAnalysis({ state: wordState("fleeting") })} documentId="d1" />);
    expect(firstSignal.aborted).toBe(true);
    await act(async () => resolve(saved("CREATED")));

    expect(screen.getByRole("button", { name: "단어장에 저장" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "저장됨" })).toBeNull();
    expect(screen.queryByText("단어장에 저장했습니다.")).toBeNull();
  });
});

describe("저장 취소", () => {
  async function saveFirst() {
    saveWord.mockResolvedValue(saved("CREATED", "v1"));
    renderPanel(wordState("ephemeral"));
    await userEvent.click(screen.getByRole("button", { name: "단어장에 저장" }));
  }

  it("단어 전체가 삭제된다는 확인을 거친 뒤에만 DELETE를 보내고, 끝나면 다시 저장할 수 있다", async () => {
    deleteVocabulary.mockResolvedValue(undefined);
    await saveFirst();

    await userEvent.click(screen.getByRole("button", { name: "저장 취소" }));
    const confirm = screen.getByRole("group", { name: "저장 취소 확인" });
    expect(confirm.textContent).toContain("모든 문맥·복습 기록");
    expect(confirm.textContent).toContain("이 문서의 문맥만 지우는 것이 아닙니다");
    expect(deleteVocabulary).not.toHaveBeenCalled();

    await userEvent.click(within(confirm).getByRole("button", { name: "단어 전체 삭제" }));

    expect(deleteVocabulary).toHaveBeenCalledWith("v1");
    expect(screen.getByRole("button", { name: "단어장에 저장" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "저장됨" })).toBeNull();
  });

  it("'돌아가기'는 저장 상태를 그대로 둔다", async () => {
    await saveFirst();
    await userEvent.click(screen.getByRole("button", { name: "저장 취소" }));
    await userEvent.click(screen.getByRole("button", { name: "돌아가기" }));

    expect(deleteVocabulary).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "저장됨" })).toBeTruthy();
    expect(screen.queryByRole("group", { name: "저장 취소 확인" })).toBeNull();
  });

  it("삭제가 실패하면 알리고 저장됨 상태를 유지한다", async () => {
    deleteVocabulary.mockRejectedValue(new TypeError("Failed to fetch"));
    await saveFirst();
    await userEvent.click(screen.getByRole("button", { name: "저장 취소" }));
    await userEvent.click(screen.getByRole("button", { name: "단어 전체 삭제" }));

    expect(screen.getByRole("alert").textContent).toContain("삭제하지 못했습니다");
    expect(screen.getByRole("button", { name: "저장됨" })).toBeTruthy();
  });
});
