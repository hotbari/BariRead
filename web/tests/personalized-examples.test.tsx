import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const createPersonalizedExamples = vi.hoisted(() => vi.fn());
const getVocabulary = vi.hoisted(() => vi.fn());
const listDocuments = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api/ai", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/ai")>()),
  createPersonalizedExamples,
}));
vi.mock("@/lib/api/vocabulary", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/vocabulary")>()),
  getVocabulary,
}));
vi.mock("@/lib/api/documents", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/documents")>()),
  listDocuments,
}));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

import { PersonalizedExamplesSection } from "@/components/vocabulary/personalized-examples";
import { VocabularyDetailView } from "@/components/vocabulary/vocabulary-detail-view";
import {
  AiBusyError,
  AiDailyLimitError,
  AiInvalidResponseError,
  PersonalizedWordNotFoundError,
  type PersonalizedExamples,
} from "@/lib/api/ai";
import { formatResetTime } from "@/lib/format-time";
import { detail } from "./vocabulary-fixtures";

const BUTTON = "내 단어로 예문 만들기";

const examples = (overrides: Partial<PersonalizedExamples> = {}): PersonalizedExamples => ({
  vocabulary_id: "v1",
  term: "ephemeral",
  lemma: "ephemeral",
  examples: [
    { sentence: "The ephemeral mist faded by noon.", translation: "덧없는 안개가 정오에 걷혔다." },
    { sentence: "Ephemeral joys fill a long trip.", translation: "덧없는 기쁨이 긴 여행을 채운다." },
  ],
  contexts_used: 2,
  ai_generated: true,
  cached: false,
  model: "fake-model",
  ...overrides,
});

/** 응답을 원하는 때 돌려주기 위한 보류 요청 */
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

beforeEach(() => {
  createPersonalizedExamples.mockReset();
  getVocabulary.mockReset();
  listDocuments.mockReset();
  listDocuments.mockResolvedValue([]);
  getVocabulary.mockImplementation(async (id: string) => detail({ id, term: id === "v2" ? "ubiquitous" : "ephemeral" }));
});

describe("단어 상세의 개인별 예문", () => {
  it("단어 상세를 열기만 해서는 예문 API를 호출하지 않고, 버튼을 보여 준다", async () => {
    render(<VocabularyDetailView vocabularyId="v1" />);

    expect(await screen.findByRole("button", { name: BUTTON })).toBeTruthy();
    expect(createPersonalizedExamples).not.toHaveBeenCalled();
  });

  it("버튼을 누르면 그 단어의 id로 한 번 호출하고, 요청 중에는 로딩 안내와 비활성 버튼을 보인다", async () => {
    const pending = deferred<PersonalizedExamples>();
    createPersonalizedExamples.mockReturnValue(pending.promise);
    render(<VocabularyDetailView vocabularyId="v1" />);

    await userEvent.click(await screen.findByRole("button", { name: BUTTON }));

    expect(createPersonalizedExamples).toHaveBeenCalledTimes(1);
    expect(createPersonalizedExamples.mock.calls[0][0]).toBe("v1");
    expect(screen.getByRole("status").textContent).toContain("예문을 만드는 중");
    const button = screen.getByRole("button", { name: "예문을 만드는 중…" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
  });

  it("요청 중에 다시 눌러도 중복 요청하지 않는다", async () => {
    const pending = deferred<PersonalizedExamples>();
    createPersonalizedExamples.mockReturnValue(pending.promise);
    render(<PersonalizedExamplesSection vocabularyId="v1" />);

    const button = screen.getByRole("button", { name: BUTTON });
    await userEvent.dblClick(button);
    await userEvent.click(button);
    expect(createPersonalizedExamples).toHaveBeenCalledTimes(1);
  });

  it("화면이 다시 그려지기 전에 같은 틱에 두 번 눌려도 한 번만 요청한다", async () => {
    createPersonalizedExamples.mockReturnValue(new Promise(() => {}));
    render(<PersonalizedExamplesSection vocabularyId="v1" />);

    const button = screen.getByRole("button", { name: BUTTON });
    act(() => {
      button.click();
      button.click();
    });

    expect(createPersonalizedExamples).toHaveBeenCalledTimes(1);
  });

  it("성공하면 'AI가 생성한 예문' 표시와 참고한 문맥 수, 예문과 번역 목록을 보인다", async () => {
    createPersonalizedExamples.mockResolvedValue(examples());
    render(<PersonalizedExamplesSection vocabularyId="v1" />);

    await userEvent.click(screen.getByRole("button", { name: BUTTON }));

    const list = await screen.findByRole("list", { name: "AI가 생성한 예문 목록" });
    const items = within(list).getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual([
      "The ephemeral mist faded by noon.덧없는 안개가 정오에 걷혔다.",
      "Ephemeral joys fill a long trip.덧없는 기쁨이 긴 여행을 채운다.",
    ]);
    expect(screen.getByText("AI가 생성한 예문", { selector: "strong" })).toBeTruthy();
    expect(screen.getByText("저장한 문맥 2개를 참고했습니다.")).toBeTruthy();
    expect(screen.queryByRole("status")).toBeNull();
    expect((screen.getByRole("button", { name: BUTTON }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("저장된 문맥이 없으면 그렇게 안내하고, 예문이 비어 있으면 빈 목록 대신 안내한다", async () => {
    createPersonalizedExamples.mockResolvedValue(examples({ contexts_used: 0, examples: [] }));
    render(<PersonalizedExamplesSection vocabularyId="v1" />);

    await userEvent.click(screen.getByRole("button", { name: BUTTON }));

    expect(await screen.findByText("저장한 문맥이 없어 단어만으로 만들었습니다.")).toBeTruthy();
    expect(screen.getByText("만들어진 예문이 없습니다.")).toBeTruthy();
    expect(screen.queryByRole("list")).toBeNull();
  });

  it("예문 문자열의 HTML은 해석하지 않고 글자 그대로 보인다", async () => {
    const sentence = '<img src=x onerror="window.__pwned=1">Ephemeral <b>joy</b>';
    createPersonalizedExamples.mockResolvedValue(
      examples({ examples: [{ sentence, translation: "<script>window.__pwned=2</script>덧없는" }] }),
    );
    const { container } = render(<PersonalizedExamplesSection vocabularyId="v1" />);

    await userEvent.click(screen.getByRole("button", { name: BUTTON }));

    expect(await screen.findByText(sentence)).toBeTruthy();
    expect(screen.getByText("<script>window.__pwned=2</script>덧없는")).toBeTruthy();
    expect(container.querySelector("img, b, script")).toBeNull();
  });

  it("같은 단어를 다시 눌러도 이전 결과는 지워지고 새 결과만 보인다", async () => {
    createPersonalizedExamples.mockResolvedValueOnce(examples());
    render(<PersonalizedExamplesSection vocabularyId="v1" />);
    await userEvent.click(screen.getByRole("button", { name: BUTTON }));
    await screen.findByText("The ephemeral mist faded by noon.");

    const second = deferred<PersonalizedExamples>();
    createPersonalizedExamples.mockReturnValueOnce(second.promise);
    await userEvent.click(screen.getByRole("button", { name: BUTTON }));

    // 응답을 기다리는 동안 이전 예문은 보이지 않는다.
    expect(screen.queryByText("The ephemeral mist faded by noon.")).toBeNull();
    second.resolve(examples({ examples: [{ sentence: "A second, fresh sentence.", translation: "새 문장." }] }));

    expect(await screen.findByText("A second, fresh sentence.")).toBeTruthy();
    expect(screen.queryByText("The ephemeral mist faded by noon.")).toBeNull();
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    expect(createPersonalizedExamples).toHaveBeenCalledTimes(2);
  });

  it("실패 뒤 '다시 시도'는 새 요청을 보내고 성공하면 오류가 사라진다", async () => {
    createPersonalizedExamples.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    render(<PersonalizedExamplesSection vocabularyId="v1" />);
    await userEvent.click(screen.getByRole("button", { name: BUTTON }));

    expect((await screen.findByRole("alert")).textContent).toContain("요청을 처리하지 못했습니다");

    createPersonalizedExamples.mockResolvedValueOnce(examples());
    await userEvent.click(screen.getByRole("button", { name: "다시 시도" }));

    expect(await screen.findByText("The ephemeral mist faded by noon.")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(createPersonalizedExamples).toHaveBeenCalledTimes(2);
  });
});

describe("예문 생성 오류 안내", () => {
  async function failWith(error: unknown) {
    createPersonalizedExamples.mockRejectedValue(error);
    render(<PersonalizedExamplesSection vocabularyId="v1" />);
    await userEvent.click(screen.getByRole("button", { name: BUTTON }));
    return screen.findByRole("alert");
  }

  it("404(없거나 남의 단어)는 단어를 찾을 수 없다고 안내하고 다시 시도를 권하지 않는다", async () => {
    const alert = await failWith(new PersonalizedWordNotFoundError({ detail: "x" }));

    expect(alert.textContent).toContain("저장한 단어를 찾을 수 없습니다");
    expect(screen.queryByRole("button", { name: "다시 시도" })).toBeNull();
    // 오류가 있어도 예문 만들기 버튼은 다시 쓸 수 있다.
    expect((screen.getByRole("button", { name: BUTTON }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("429(일일 한도)는 다시 시도할 수 있는 시각을 보이고, 그 시각 전에는 다시 시도 버튼을 막는다", async () => {
    const resetsAt = "2099-01-01T00:00:00Z";
    const alert = await failWith(new AiDailyLimitError(resetsAt, { detail: "x" }, 3600));

    expect(alert.textContent).toContain("오늘의 AI 사용 한도를 모두 썼습니다");
    expect(alert.textContent).toContain(`한도는 ${formatResetTime(resetsAt)}에 초기화됩니다.`);
    expect((screen.getByRole("button", { name: "다시 시도" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("503(동시 호출 상한)은 잠시 뒤 다시 시도하라는 안내와 대기 시간을 보이고 다시 시도할 수 있다", async () => {
    const alert = await failWith(new AiBusyError({ detail: "x" }, true, 7));

    expect(alert.textContent).toContain("지금 AI 요청이 몰려 있습니다");
    expect(alert.textContent).toContain("7초쯤 뒤에 다시 시도해 주세요.");
    expect((screen.getByRole("button", { name: "다시 시도" }) as HTMLButtonElement).disabled).toBe(false);
  });

  it("AI 응답 검증 실패(502)는 다시 시도하라고 안내한다", async () => {
    const alert = await failWith(new AiInvalidResponseError({ detail: "x" }, true));

    expect(alert.textContent).toContain("AI 응답을 확인하지 못했습니다");
    expect(screen.getByRole("button", { name: "다시 시도" })).toBeTruthy();
  });

  it("네트워크 오류는 일반 오류 문구와 다시 시도를 보인다", async () => {
    const alert = await failWith(new TypeError("Failed to fetch"));

    expect(alert.textContent).toContain("요청을 처리하지 못했습니다");
    expect(screen.getByRole("button", { name: "다시 시도" })).toBeTruthy();
  });
});

describe("다른 단어로 이동", () => {
  it("요청 중에 다른 단어 상세로 이동하면 이전 요청을 취소하고, 늦게 온 응답은 새 화면에 나타나지 않는다", async () => {
    const first = deferred<PersonalizedExamples>();
    createPersonalizedExamples.mockReturnValueOnce(first.promise);
    const { rerender } = render(<VocabularyDetailView vocabularyId="v1" />);
    await userEvent.click(await screen.findByRole("button", { name: BUTTON }));
    const signal = createPersonalizedExamples.mock.calls[0][1].signal as AbortSignal;
    expect(signal.aborted).toBe(false);

    rerender(<VocabularyDetailView vocabularyId="v2" />);
    expect((await screen.findByRole("heading", { level: 1 })).textContent).toBe("ubiquitous");
    expect(signal.aborted).toBe(true);

    first.resolve(examples({ examples: [{ sentence: "STALE answer for the old word.", translation: "이전 단어" }] }));
    await Promise.resolve();

    expect(screen.queryByText("STALE answer for the old word.")).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();
    expect(createPersonalizedExamples).toHaveBeenCalledTimes(1);
    // 새 단어에서는 처음 상태이며, 새 단어로 다시 요청할 수 있다.
    createPersonalizedExamples.mockResolvedValueOnce(examples({ vocabulary_id: "v2" }));
    await userEvent.click(screen.getByRole("button", { name: BUTTON }));
    expect(createPersonalizedExamples.mock.calls[1][0]).toBe("v2");
  });

  it("같은 화면이 다른 단어로 재사용돼도 이전 단어의 결과와 진행 상태가 남지 않는다", async () => {
    createPersonalizedExamples.mockResolvedValueOnce(examples());
    const { rerender } = render(<PersonalizedExamplesSection vocabularyId="v1" />);
    await userEvent.click(screen.getByRole("button", { name: BUTTON }));
    await screen.findByText("The ephemeral mist faded by noon.");

    rerender(<PersonalizedExamplesSection vocabularyId="v2" />);

    expect(screen.queryByText("The ephemeral mist faded by noon.")).toBeNull();
    expect(screen.queryByRole("list")).toBeNull();
    expect(createPersonalizedExamples).toHaveBeenCalledTimes(1);
  });

  it("요청 중에 단어가 바뀌면 이전 요청을 취소하고, 새 단어의 버튼은 곧바로 쓸 수 있다", async () => {
    const first = deferred<PersonalizedExamples>();
    createPersonalizedExamples.mockReturnValueOnce(first.promise);
    const { rerender } = render(<PersonalizedExamplesSection vocabularyId="v1" />);
    await userEvent.click(screen.getByRole("button", { name: BUTTON }));
    const signal = createPersonalizedExamples.mock.calls[0][1].signal as AbortSignal;

    rerender(<PersonalizedExamplesSection vocabularyId="v2" />);

    expect(signal.aborted).toBe(true);
    first.reject(new DOMException("aborted", "AbortError"));
    await Promise.resolve();
    expect(screen.queryByRole("alert")).toBeNull();
    const button = screen.getByRole("button", { name: BUTTON }) as HTMLButtonElement;
    expect(button.disabled).toBe(false);

    createPersonalizedExamples.mockResolvedValueOnce(examples({ vocabulary_id: "v2" }));
    await userEvent.click(button);
    await waitFor(() => expect(createPersonalizedExamples).toHaveBeenCalledTimes(2));
    expect(createPersonalizedExamples.mock.calls[1][0]).toBe("v2");
  });

  it("화면을 떠나면 진행 중인 요청을 취소한다", async () => {
    createPersonalizedExamples.mockReturnValue(new Promise(() => {}));
    const { unmount } = render(<PersonalizedExamplesSection vocabularyId="v1" />);
    await userEvent.click(screen.getByRole("button", { name: BUTTON }));
    const signal = createPersonalizedExamples.mock.calls[0][1].signal as AbortSignal;

    unmount();

    expect(signal.aborted).toBe(true);
  });
});
