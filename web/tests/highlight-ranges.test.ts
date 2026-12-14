import { describe, expect, it } from "vitest";

import { annotation } from "./annotation-fixtures";
import { annotationRange, groupBySegment, pageRatio, sliceHighlights } from "@/lib/highlight-ranges";

describe("annotationRange", () => {
  it("코드 포인트 오프셋을 UTF-16 구간으로 바꾼다(이모지·서로게이트 문자 뒤의 글)", () => {
    const text = "😀𠮷 river bank"; // 코드 포인트: 😀(0) 𠮷(1) 공백(2) river(3~8)
    const range = annotationRange(annotation({ selected_text: "river", start_offset: 3, end_offset: 8 }), text);

    expect(range).toMatchObject({ id: "a1", color: "YELLOW", hasNote: false, start: 5, end: 10 });
    expect(text.slice(range!.start, range!.end)).toBe("river");
  });

  it("선택 원문이 이모지를 포함해도 구간 끝이 쌍 한가운데에 놓이지 않는다", () => {
    const text = "a😀b😀c";
    const range = annotationRange(annotation({ selected_text: "b😀", start_offset: 2, end_offset: 4 }), text);

    expect(range).toMatchObject({ start: 3, end: 6 });
  });

  it("그 위치의 글이 선택 원문과 다르면(세그먼트가 바뀜) 칠하지 않는다", () => {
    expect(annotationRange(annotation({ selected_text: "stream" }), "The river bank")).toBeNull();
  });

  it("오프셋이나 선택 원문이 비어 있는 옛 기록은 칠하지 않는다", () => {
    expect(annotationRange(annotation({ start_offset: null }), "The river bank")).toBeNull();
    expect(annotationRange(annotation({ end_offset: null }), "The river bank")).toBeNull();
    expect(annotationRange(annotation({ selected_text: null }), "The river bank")).toBeNull();
  });

  it("색이 비어 있으면 노랑으로, 메모가 있으면 hasNote로 본다", () => {
    const range = annotationRange(annotation({ color: null, note: "기억" }), "The river bank");
    expect(range).toMatchObject({ color: "YELLOW", hasNote: true });
  });
});

describe("sliceHighlights", () => {
  const range = (id: string, start: number, end: number, color: "YELLOW" | "GREEN" = "YELLOW", hasNote = false) => ({
    id,
    start,
    end,
    color,
    hasNote,
  });

  it("주석이 없으면 칠하지 않는 한 조각이다", () => {
    expect(sliceHighlights(10, [])).toEqual([{ start: 0, end: 10, ids: [], color: null, noteEnds: false }]);
  });

  it("앞뒤 글과 칠한 부분을 나눈다", () => {
    const slices = sliceHighlights(10, [range("a", 2, 5)]);

    expect(slices.map((s) => [s.start, s.end, s.ids])).toEqual([
      [0, 2, []],
      [2, 5, ["a"]],
      [5, 10, []],
    ]);
  });

  it("겹치는 주석은 모든 경계에서 나누고 겹친 조각에는 id를 모두 달며, 나중 주석의 색이 위에 온다", () => {
    const slices = sliceHighlights(10, [range("a", 1, 6, "YELLOW"), range("b", 4, 8, "GREEN")]);

    expect(slices.map((s) => [s.start, s.end, s.ids, s.color])).toEqual([
      [0, 1, [], null],
      [1, 4, ["a"], "YELLOW"],
      [4, 6, ["a", "b"], "GREEN"],
      [6, 8, ["b"], "GREEN"],
      [8, 10, [], null],
    ]);
  });

  it("같은 구간에 두 번 칠해도 한 조각이고, 메모는 끝나는 조각에만 표시한다", () => {
    const slices = sliceHighlights(10, [range("a", 2, 6, "YELLOW", true), range("b", 2, 4)]);

    expect(slices.map((s) => [s.start, s.end, s.ids, s.noteEnds])).toEqual([
      [0, 2, [], false],
      [2, 4, ["a", "b"], false],
      [4, 6, ["a"], true],
      [6, 10, [], false],
    ]);
  });
});

describe("groupBySegment", () => {
  it("세그먼트별로 모아 만든 순서로 두고, 세그먼트를 모르는(null) 주석은 뺀다", () => {
    const groups = groupBySegment([
      annotation({ id: "late", created_at: "2026-12-13T10:00:00Z" }),
      annotation({ id: "other", segment_id: "s2" }),
      annotation({ id: "orphan", segment_id: null }),
      annotation({ id: "early", created_at: "2026-12-13T08:00:00Z" }),
    ]);

    expect([...groups.keys()]).toEqual(["s1", "s2"]);
    expect(groups.get("s1")!.map((a) => a.id)).toEqual(["early", "late"]);
  });
});

describe("pageRatio", () => {
  const segments = [
    { id: "s1", original_text: "ab cd" }, // 공백 제외 4자
    { id: "s2", original_text: "ef gh" }, // 4자
  ];

  it("앞 세그먼트의 글자 수와 세그먼트 안 위치를 공백 제외로 센다", () => {
    expect(pageRatio(segments, "s1", 0)).toBe(0);
    expect(pageRatio(segments, "s2", 0)).toBe(0.5);
    expect(pageRatio(segments, "s2", 3)).toBe(0.75); // 앞 세그먼트 4자 + "ef " 중 공백 제외 2자 = 6/8
  });

  it("페이지에 없는 세그먼트는 0이다", () => {
    expect(pageRatio(segments, "missing", 0)).toBe(0);
  });
});
