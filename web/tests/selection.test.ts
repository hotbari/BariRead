import { describe, expect, it } from "vitest";

import {
  buildSegmentSelection,
  classifyText,
  locateInSegments,
  normalizeWithMap,
  SENTENCE_MAX_CHARS,
  TRANSLATION_MAX_CHARS,
  WORD_MAX_CHARS,
} from "@/lib/selection";

describe("classifyText", () => {
  it("공백 없는 짧은 글은 단어", () => {
    expect(classifyText("ephemeral")).toBe("word");
    expect(classifyText("don't")).toBe("word");
  });

  it("공백 없는 글이라도 단어 상한을 넘으면 문장", () => {
    expect(classifyText("a".repeat(WORD_MAX_CHARS))).toBe("word");
    expect(classifyText("a".repeat(WORD_MAX_CHARS + 1))).toBe("sentence");
  });

  it("한 문장은 문장(끝 마침표·인용부호 포함)", () => {
    expect(classifyText("The cat sat on the mat.")).toBe("sentence");
    expect(classifyText("a few words")).toBe("sentence");
    expect(classifyText("He said, \"Stop!\"")).toBe("sentence");
  });

  it("문장이 둘 이상이면 문단", () => {
    expect(classifyText("It rained. We stayed home.")).toBe("paragraph");
    expect(classifyText("Is it? Yes.")).toBe("paragraph");
    expect(classifyText("끝났다. 다음이다.")).toBe("paragraph");
  });

  it("한 문장이어도 문장 상한을 넘으면 문단", () => {
    expect(classifyText(`${"word ".repeat(SENTENCE_MAX_CHARS / 5)}end`)).toBe("paragraph");
  });
});

describe("buildSegmentSelection", () => {
  it("선택 글과 코드 포인트 오프셋을 만든다", () => {
    const text = "Hello world";
    const selection = buildSegmentSelection("s1", text, 6, 11, false);
    expect(selection).toMatchObject({ segmentId: "s1", text: "world", startOffset: 6, endOffset: 11, kind: "word", clipped: false });
  });

  it("앞뒤 공백을 잘라 내고 오프셋도 그만큼 옮긴다(서버는 원문 위치와 정확히 같아야 한다)", () => {
    const selection = buildSegmentSelection("s1", "one two three", 3, 8, false);
    expect(selection).toMatchObject({ text: "two", startOffset: 4, endOffset: 7 });
  });

  it("서로게이트 쌍이 앞에 있으면 UTF-16 인덱스가 아니라 코드 포인트 인덱스를 보낸다", () => {
    const text = "😀😀 river bank";
    const start = text.indexOf("river"); // UTF-16 5
    const selection = buildSegmentSelection("s1", text, start, start + 5, false);
    expect(selection).toMatchObject({ text: "river", startOffset: 3, endOffset: 8 });
    // 서버(파이썬)의 original_text[start:end]와 같은 글이어야 한다.
    const codePoints = Array.from(text);
    expect(codePoints.slice(selection!.startOffset, selection!.endOffset).join("")).toBe(selection!.text);
  });

  it("선택 안에 이모지가 있어도 끝 오프셋이 코드 포인트로 센다", () => {
    const text = "I ❤️ 😀 it";
    const selection = buildSegmentSelection("s1", text, 0, text.length, false)!;
    expect(selection.endOffset).toBe(Array.from(text).length);
  });

  it("서로게이트 쌍 가운데에서 끝난 선택은 쌍 전체를 포함하도록 넓힌다", () => {
    const text = "ab😀cd";
    const selection = buildSegmentSelection("s1", text, 0, 3, false)!; // 😀의 앞 절반에서 끝남
    expect(selection.text).toBe("ab😀");
    expect(selection.endOffset).toBe(3);
  });

  it("글자·숫자가 없는 선택(공백·기호만)은 null", () => {
    expect(buildSegmentSelection("s1", "a — b", 1, 4, false)).toBeNull();
    expect(buildSegmentSelection("s1", "   ", 0, 3, false)).toBeNull();
  });

  it("번역 상한을 넘으면 tooLong", () => {
    const text = `${"word ".repeat(TRANSLATION_MAX_CHARS / 5)}end.`;
    expect(buildSegmentSelection("s1", text, 0, text.length, true)).toMatchObject({ kind: "paragraph", tooLong: true, clipped: true });
  });
});

describe("normalizeWithMap / locateInSegments", () => {
  it("공백을 하나로 줄이고 원래 인덱스를 기억한다", () => {
    const { text, map } = normalizeWithMap("  a \n  b ");
    expect(text).toBe("a b");
    expect(map).toEqual([2, 7, 7]); // 공백 한 칸은 뒤따르는 글자의 위치를 가리킨다
  });

  it("줄바꿈이 다른 텍스트 레이어 글을 세그먼트에서 찾아 원문 위치를 돌려준다", () => {
    const segments = [
      { id: "s1", original_text: "Intro line." },
      { id: "s2", original_text: "The quick  brown\nfox jumps." },
    ];
    const found = locateInSegments("quick brown fox", segments, 0.5);
    expect(found).toMatchObject({ segmentId: "s2", start: 4, end: 20 });
    expect(segments[1].original_text.slice(found!.start, found!.end)).toBe("quick  brown\nfox");
  });

  it("같은 글이 여러 번 나오면 레이어 안의 위치 비율에 가까운 쪽을 고른다", () => {
    const segments = [
      { id: "s1", original_text: "bank of the river" },
      { id: "s2", original_text: "filler filler filler" },
      { id: "s3", original_text: "the bank approved the loan" },
    ];
    expect(locateInSegments("bank", segments, 0.05)?.segmentId).toBe("s1");
    expect(locateInSegments("bank", segments, 0.95)?.segmentId).toBe("s3");
  });

  it("못 찾거나 빈 글이면 null", () => {
    expect(locateInSegments("zzz", [{ id: "s1", original_text: "abc" }], 0)).toBeNull();
    expect(locateInSegments("   ", [{ id: "s1", original_text: "abc" }], 0)).toBeNull();
  });
});
