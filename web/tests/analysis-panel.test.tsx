import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const usage = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api/ai", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/ai")>()),
  getAiUsage: usage,
}));

import { AnalysisPanel } from "@/components/reader/analysis-panel";
import type { AnalysisState } from "@/hooks/use-analysis";
import {
  AiBusyError,
  AiDailyLimitError,
  AiProviderError,
  AiRefusedError,
  AiTimeoutError,
  SelectionMismatchError,
  SelectionTooLongError,
  type SentenceAnalysis,
  type WordAnalysis,
} from "@/lib/api/ai";
import { formatResetTime } from "@/lib/format-time";
import type { TranslationResult } from "@/lib/api/translations";
import type { SegmentSelection } from "@/lib/selection";
import { idleAnalysis } from "./reader-harness";

const selection: SegmentSelection = {
  segmentId: "s1",
  text: "ephemeral",
  startOffset: 0,
  endOffset: 9,
  kind: "word",
  clipped: false,
  tooLong: false,
};
const context = { previous_sentence: "Before it.", sentence: "An ephemeral joy.", next_sentence: "After it." };

const word = (overrides: Partial<WordAnalysis> = {}): WordAnalysis => ({
  lemma: "ephemeral",
  part_of_speech: "형용사",
  contextual_meaning: "덧없는",
  dictionary_definition: "lasting for a very short time",
  etymology: "그리스어 ephemeros에서 왔다.",
  etymology_uncertain: false,
  related_words: [{ word: "ephemera", relation: "명사형" }],
  example_sentences: [
    { category: "general", sentence: "Fame is ephemeral.", translation: "명성은 덧없다." },
    { category: "academic", sentence: "Ephemeral data are discarded.", translation: "일시적 데이터는 버려진다." },
  ],
  similar_words: [{ word: "transient", difference: "더 격식 있는 표현" }],
  selected_text: "ephemeral",
  context,
  ai_generated: true,
  cached: false,
  model: "m",
  ...overrides,
});
const sentence: SentenceAnalysis = {
  translation: "덧없는 기쁨이었다.",
  structure: "주어 + 동사 구조",
  key_grammar: [{ point: "관사", explanation: "an을 썼다." }],
  key_vocabulary: [{ term: "joy", meaning: "기쁨" }],
  contextual_meaning: "앞 문장을 이어 받는다.",
  similar_expressions: [{ expression: "fleeting joy", explanation: "비슷한 뜻" }],
  selected_text: "An ephemeral joy.",
  context,
  ai_generated: true,
  cached: false,
  model: "m",
};
const translation: TranslationResult = {
  id: "t1",
  document_id: "d1",
  segment_id: "s1",
  source_text: "Entropy always increases.",
  translated_text: "엔트로피(entropy)는 항상 증가한다.",
  source_language: "en",
  target_language: "ko",
  terms: [{ term: "entropy", translation: "엔트로피", explanation: "무질서도" }],
  context: {},
  model: "m",
  ai_generated: true,
  created_at: "2026-12-11T00:00:00Z",
  cached: false,
};

const target = (kind: "word" | "sentence" | "translation") => ({ kind, selection });
function renderPanel(state: AnalysisState, overrides: Parameters<typeof idleAnalysis>[0] = {}) {
  const controller = idleAnalysis({ state, ...overrides });
  const view = render(<AnalysisPanel controller={controller} documentId="d1" />);
  return { controller, ...view };
}

beforeEach(() => {
  usage.mockReset();
  usage.mockResolvedValue({ remaining: 17, request_limit: 20 });
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("AnalysisPanel 상태", () => {
  it("아무것도 고르지 않았을 때는 PC 패널에 사용법을 안내하고 닫기 버튼은 없다", () => {
    renderPanel({ phase: "idle" });

    const panel = screen.getByRole("complementary", { name: "번역 및 AI 분석" });
    expect(panel.textContent).toContain("드래그하면");
    expect(panel.className).toContain("max-lg:hidden"); // 모바일에서는 시트가 없다
    expect(screen.queryByRole("button", { name: "분석 패널 닫기" })).toBeNull();
  });

  it("요청 중에는 로딩을 알리고 선택한 글을 보여 준다", () => {
    renderPanel({ phase: "loading", target: target("word") });

    expect(screen.getByRole("status").textContent).toContain("단어를 분석하는 중입니다");
    expect(screen.getByRole("complementary").textContent).toContain("ephemeral");
    expect(screen.getByRole("complementary").className).not.toContain("max-lg:hidden");
  });

  it("단어 분석의 모든 항목과 'AI가 생성한 설명' 안내를 보여 준다", () => {
    renderPanel({ phase: "success", target: target("word"), result: { kind: "word", data: word() } });

    const text = screen.getByRole("complementary").textContent!;
    for (const part of [
      "AI가 생성한 설명",
      "ephemeral",
      "형용사",
      "덧없는",
      "lasting for a very short time",
      "그리스어 ephemeros에서 왔다.",
      "ephemera",
      "명사형",
      "일반 예문",
      "Fame is ephemeral.",
      "명성은 덧없다.",
      "학술 예문",
      "Ephemeral data are discarded.",
      "transient",
      "더 격식 있는 표현",
      "분석에 사용한 문맥",
    ]) {
      expect(text).toContain(part);
    }
    expect(text).not.toContain("불확실");
  });

  it("어원이 불확실하면 눈에 띄는 '불확실' 표시와 경고를 붙인다", () => {
    renderPanel({ phase: "success", target: target("word"), result: { kind: "word", data: word({ etymology_uncertain: true }) } });

    const note = screen.getByRole("note");
    expect(note.textContent).toContain("불확실");
    expect(note.textContent).toContain("확신하지 못했습니다");
    expect(screen.getByRole("complementary").textContent).toContain("그리스어 ephemeros에서 왔다.");
  });

  it("어원이 없으면 없다고 알린다", () => {
    renderPanel({
      phase: "success",
      target: target("word"),
      result: { kind: "word", data: word({ etymology: null, etymology_uncertain: true }) },
    });

    expect(screen.getByRole("complementary").textContent).toContain("확실한 어원 정보가 없습니다");
  });

  it("문장 분석은 원문과 번역을 구분해 보여 준다", () => {
    renderPanel({ phase: "success", target: target("sentence"), result: { kind: "sentence", data: sentence } });

    const text = screen.getByRole("complementary").textContent!;
    expect(text).toMatch(/원문.*An ephemeral joy\./);
    expect(text).toMatch(/번역.*덧없는 기쁨이었다\./);
    for (const part of ["주어 + 동사 구조", "관사", "joy", "기쁨", "앞 문장을 이어 받는다.", "fleeting joy"]) {
      expect(text).toContain(part);
    }
  });

  it("번역 결과는 원문과 번역문, 전문 용어를 함께 보여 준다", () => {
    renderPanel({ phase: "success", target: target("translation"), result: { kind: "translation", data: translation } });

    const text = screen.getByRole("complementary").textContent!;
    expect(text).toContain("Entropy always increases.");
    expect(text).toContain("엔트로피(entropy)는 항상 증가한다.");
    expect(text).toContain("AI가 번역한 결과");
    expect(text).toContain("무질서도");
  });

  it("오늘 남은 AI 호출 횟수를 작게 보여 준다", async () => {
    renderPanel({ phase: "idle" });
    await act(async () => {});

    expect(screen.getByText(/오늘 남은 AI 호출 17\/20회/)).toBeTruthy();
  });

  it("사용량을 읽지 못해도 패널은 그대로 동작한다", async () => {
    usage.mockRejectedValue(new Error("x"));
    renderPanel({ phase: "idle" });
    await act(async () => {});

    expect(screen.queryByText(/오늘 남은 AI 호출/)).toBeNull();
  });
});

describe("AnalysisPanel 오류", () => {
  it.each([
    [new AiTimeoutError({}, true), "AI 응답이 늦어지고 있습니다"],
    [new AiBusyError({}, true, 8), "AI 요청이 몰려 있습니다"],
    [new AiProviderError({}, false), "AI 서비스 설정에 문제"],
    [new TypeError("Failed to fetch"), "요청을 처리하지 못했습니다"],
  ])("%s → 코드별 문구", (error, message) => {
    renderPanel({ phase: "error", target: target("word"), error });

    expect(screen.getByRole("alert").textContent).toContain(message);
  });

  it("재시도할 수 있는 오류에는 '다시 시도'가 있고 누르면 retry를 부른다", async () => {
    const { controller } = renderPanel({ phase: "error", target: target("word"), error: new AiTimeoutError({}, true) });

    await userEvent.setup().click(screen.getByRole("button", { name: "다시 시도" }));

    expect(controller.retry).toHaveBeenCalledTimes(1);
  });

  it("Retry-After가 있으면 몇 초 뒤에 다시 시도하라고 안내한다", () => {
    renderPanel({ phase: "error", target: target("word"), error: new AiBusyError({}, true, 8) });

    expect(screen.getByRole("alert").textContent).toContain("8초쯤 뒤에 다시 시도");
    expect(screen.getByRole("button", { name: "다시 시도" })).toBeTruthy();
  });

  it("AI가 거부한 선택과 선택 오류에는 다시 시도 버튼이 없다", () => {
    const refused = renderPanel({ phase: "error", target: target("word"), error: new AiRefusedError({}, false) });
    expect(screen.getByRole("alert").textContent).toContain("거부");
    expect(screen.queryByRole("button", { name: "다시 시도" })).toBeNull();
    refused.unmount();

    const mismatch = renderPanel({ phase: "error", target: target("word"), error: new SelectionMismatchError({}) });
    expect(screen.getByRole("alert").textContent).toContain("본문과 맞지 않습니다");
    expect(screen.queryByRole("button", { name: "다시 시도" })).toBeNull();
    mismatch.unmount();

    renderPanel({ phase: "error", target: target("word"), error: new SelectionTooLongError({}) });
    expect(screen.getByRole("alert").textContent).toContain("너무 깁니다");
  });

  describe("한도 초과(429)", () => {
    it("초기화 시각을 보여 주고 '다시 시도'는 비활성이다", async () => {
      const resetsAt = "2099-01-01T00:00:00Z";
      const { controller } = renderPanel({ phase: "error", target: target("word"), error: new AiDailyLimitError(resetsAt, {}, 3600) });

      const alert = screen.getByRole("alert");
      expect(alert.textContent).toContain("오늘의 AI 사용 한도를 모두 썼습니다");
      expect(alert.textContent).toContain(formatResetTime(resetsAt));
      const retry = screen.getByRole("button", { name: "다시 시도" }) as HTMLButtonElement;
      expect(retry.disabled).toBe(true);
      fireEvent.click(retry);
      expect(controller.retry).not.toHaveBeenCalled();
    });

    it("초기화 시각을 모르면 계속 비활성으로 둔다", () => {
      renderPanel({ phase: "error", target: target("word"), error: new AiDailyLimitError(null, {}) });

      expect((screen.getByRole("button", { name: "다시 시도" }) as HTMLButtonElement).disabled).toBe(true);
    });

    it("초기화 시각이 지나면 다시 시도할 수 있다", () => {
      renderPanel({ phase: "error", target: target("word"), error: new AiDailyLimitError("2020-01-01T00:00:00Z", {}) });

      expect((screen.getByRole("button", { name: "다시 시도" }) as HTMLButtonElement).disabled).toBe(false);
    });

    it("화면을 연 채 초기화 시각이 지나면 버튼이 켜진다", () => {
      vi.useFakeTimers();
      try {
        vi.setSystemTime(new Date("2026-12-11T23:59:30Z"));
        renderPanel({ phase: "error", target: target("word"), error: new AiDailyLimitError("2026-12-12T00:00:00Z", {}) });
        expect((screen.getByRole("button", { name: "다시 시도" }) as HTMLButtonElement).disabled).toBe(true);

        act(() => {
          vi.advanceTimersByTime(31_000);
        });

        expect((screen.getByRole("button", { name: "다시 시도" }) as HTMLButtonElement).disabled).toBe(false);
      } finally {
        vi.useRealTimers();
      }
    });
  });
});

describe("AnalysisPanel 닫기와 독서 상태", () => {
  it("닫기 버튼과 Esc가 close를 부른다(분석 패널을 열었을 때만)", async () => {
    const { controller, unmount } = renderPanel({ phase: "loading", target: target("word") });
    expect(within(screen.getByRole("complementary")).getByRole("button", { name: "분석 패널 닫기" })).toBeTruthy();

    await userEvent.setup().click(screen.getByRole("button", { name: "분석 패널 닫기" }));
    fireEvent.keyDown(document, { key: "Escape" });

    expect(controller.close).toHaveBeenCalledTimes(2);
    unmount();

    const idle = renderPanel({ phase: "idle" });
    fireEvent.keyDown(document, { key: "Escape" });
    expect(idle.controller.close).not.toHaveBeenCalled();
  });

  it("닫기 버튼은 터치 영역이 44px 이상(size-11)이다", () => {
    renderPanel({ phase: "loading", target: target("word") });

    expect(screen.getByRole("button", { name: "분석 패널 닫기" }).className).toContain("size-11");
  });

  describe("모바일 시트가 선택한 글을 가릴 때", () => {
    /** 선택 영역(바닥 y=600)과 시트(윗변 y=400)의 위치를 흉내 낸다 */
    function layout(selectionBottom: number, sheetTop: number) {
      const range = document.createRange();
      const text = document.createElement("p");
      text.textContent = "selected text";
      document.body.append(text);
      range.selectNodeContents(text);
      Object.assign(range, { getBoundingClientRect: () => ({ top: selectionBottom - 20, bottom: selectionBottom }) });
      const sel = window.getSelection()!;
      sel.removeAllRanges();
      sel.addRange(range);
      vi.spyOn(sel, "getRangeAt").mockReturnValue(range);
      vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ top: sheetTop } as DOMRect);
      return text;
    }

    let scrollY: number;
    let scrollBy: ReturnType<typeof vi.fn>;
    let scrollTo: ReturnType<typeof vi.fn>;
    beforeEach(() => {
      scrollY = 100;
      scrollBy = vi.fn((_x: number, dy: number) => {
        scrollY += dy;
      });
      scrollTo = vi.fn();
      vi.stubGlobal("scrollBy", scrollBy);
      vi.stubGlobal("scrollTo", scrollTo);
      vi.stubGlobal("matchMedia", () => ({ matches: false }));
      Object.defineProperty(window, "scrollY", { configurable: true, get: () => scrollY });
    });
    afterEach(() => {
      document.body.replaceChildren();
      window.getSelection()?.removeAllRanges();
    });

    it("선택이 시트에 가리면 시트 위로 올리고, 닫으면 원래 스크롤 위치로 돌아간다", () => {
      layout(600, 400);
      const controller = idleAnalysis({ state: { phase: "loading", target: target("word") } });
      const { rerender } = render(<AnalysisPanel controller={controller} documentId="d1" />);

      // 선택 바닥(600)이 시트 윗변-12(388)보다 212 아래 → 212만큼 올린다
      expect(scrollBy).toHaveBeenCalledWith(0, 212);

      rerender(<AnalysisPanel controller={{ ...controller, state: { phase: "idle" } }} documentId="d1" />);
      expect(scrollTo).toHaveBeenCalledWith(0, 100);
    });

    it("사용자가 그 사이 직접 스크롤했으면 닫을 때 위치를 되돌리지 않는다", () => {
      layout(600, 400);
      const controller = idleAnalysis({ state: { phase: "loading", target: target("word") } });
      const { rerender } = render(<AnalysisPanel controller={controller} documentId="d1" />);

      scrollY += 500;
      rerender(<AnalysisPanel controller={{ ...controller, state: { phase: "idle" } }} documentId="d1" />);

      expect(scrollTo).not.toHaveBeenCalled();
    });

    it("선택이 시트에 가리지 않으면 스크롤하지 않는다", () => {
      layout(200, 400);
      render(<AnalysisPanel controller={idleAnalysis({ state: { phase: "loading", target: target("word") } })} documentId="d1" />);

      expect(scrollBy).not.toHaveBeenCalled();
    });

    it("PC 폭(우측 패널)에서는 스크롤하지 않는다", () => {
      layout(600, 400);
      vi.stubGlobal("matchMedia", () => ({ matches: true }));
      render(<AnalysisPanel controller={idleAnalysis({ state: { phase: "loading", target: target("word") } })} documentId="d1" />);

      expect(scrollBy).not.toHaveBeenCalled();
    });
  });
});
