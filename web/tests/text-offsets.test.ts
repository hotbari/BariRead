import { describe, expect, it } from "vitest";

import { codePointLength, snapToCodePointBoundary, toCodePointIndex, toUtf16Index } from "@/lib/text-offsets";

describe("toCodePointIndex", () => {
  it("BMP 글자만 있으면 UTF-16 인덱스와 같다", () => {
    expect(toCodePointIndex("hello 세계", 7)).toBe(7);
  });

  it("서로게이트 쌍(이모지)은 UTF-16에서 2칸이지만 코드 포인트로는 1칸이다", () => {
    const text = "a😀b"; // UTF-16: a(0) 😀(1,2) b(3)
    expect(text.length).toBe(4);
    expect(toCodePointIndex(text, 0)).toBe(0);
    expect(toCodePointIndex(text, 1)).toBe(1);
    expect(toCodePointIndex(text, 3)).toBe(2);
    expect(toCodePointIndex(text, 4)).toBe(3);
  });

  it("CJK 확장 글자(𠮷)와 여러 이모지가 앞에 있어도 뒤 글자의 위치가 파이썬 인덱스와 맞는다", () => {
    const text = "𠮷😀😀 word";
    const utf16Start = text.indexOf("word");
    expect(utf16Start).toBe(7);
    expect(toCodePointIndex(text, utf16Start)).toBe(4); // 파이썬: text.index("word") == 4
  });

  it("결합 문자는 코드 포인트마다 센다(파이썬 len과 같다)", () => {
    const text = "éx"; // e + 결합 악센트 + x
    expect(toCodePointIndex(text, 3)).toBe(3);
  });

  it("서로게이트 쌍 한가운데는 그 쌍 앞으로 센다", () => {
    expect(toCodePointIndex("a😀b", 2)).toBe(1);
  });

  it("범위 밖 인덱스는 끝으로 맞춘다", () => {
    expect(toCodePointIndex("a😀", 99)).toBe(2);
    expect(toCodePointIndex("a😀", -3)).toBe(0);
  });
});

describe("snapToCodePointBoundary", () => {
  it("쌍 한가운데면 방향에 따라 앞이나 뒤 경계로 옮기고, 아니면 그대로 둔다", () => {
    const text = "a😀b";
    expect(snapToCodePointBoundary(text, 2, -1)).toBe(1);
    expect(snapToCodePointBoundary(text, 2, 1)).toBe(3);
    expect(snapToCodePointBoundary(text, 1, -1)).toBe(1);
    expect(snapToCodePointBoundary(text, 3, 1)).toBe(3);
  });
});

describe("codePointLength", () => {
  it("파이썬 len과 같은 길이를 돌려준다", () => {
    expect(codePointLength("a😀b")).toBe(3);
    expect(codePointLength("")).toBe(0);
  });
});

describe("toUtf16Index", () => {
  it("BMP 글자만 있으면 같은 값이다", () => {
    expect(toUtf16Index("hello 세계", 7)).toBe(7);
  });

  it("서로게이트 쌍은 코드 포인트 1칸이 UTF-16 2칸이다", () => {
    const text = "a😀b"; // 코드 포인트: a(0) 😀(1) b(2)
    expect(toUtf16Index(text, 1)).toBe(1);
    expect(toUtf16Index(text, 2)).toBe(3);
    expect(toUtf16Index(text, 3)).toBe(4);
  });

  it("toCodePointIndex의 역이다: 𠮷😀😀 뒤의 word는 파이썬 인덱스 4가 UTF-16 7이다", () => {
    const text = "𠮷😀😀 word";
    expect(toUtf16Index(text, 4)).toBe(7);
    expect(toCodePointIndex(text, toUtf16Index(text, 4))).toBe(4);
  });

  it("글 길이를 넘는 값은 글 끝으로 본다", () => {
    expect(toUtf16Index("a😀", 99)).toBe(3);
  });
});
