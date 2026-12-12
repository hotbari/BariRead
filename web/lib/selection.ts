import { codePointLength, snapToCodePointBoundary, toCodePointIndex } from "@/lib/text-offsets";

export type SelectionKind = "word" | "sentence" | "paragraph";

/** 서버 기본 글자 수 상한(`AI_WORD_MAX_CHARS` 등). 서버 설정이 다르면 413으로 알려 주므로 화면은 기본값으로만 거른다. */
export const WORD_MAX_CHARS = 64;
export const SENTENCE_MAX_CHARS = 1000;
export const TRANSLATION_MAX_CHARS = 2000;

/** 한 세그먼트 안의 선택. `text`는 서버의 `original_text[startOffset:endOffset]`과 같고 오프셋은 코드 포인트 기준이다. */
export interface SegmentSelection {
  segmentId: string;
  text: string;
  startOffset: number;
  endOffset: number;
  kind: SelectionKind;
  /** 여러 세그먼트에 걸친 선택을 첫 세그먼트 부분으로 줄였는지 */
  clipped: boolean;
  /** 번역 글자 수 상한을 넘는지 */
  tooLong: boolean;
}

/** 마침표류 + 닫는 따옴표·괄호 뒤에 공백과 다음 글이 이어지면 문장이 끝나는 지점으로 본다. */
const SENTENCE_BREAK = /[.!?…。！？]["'”’)\]]*\s+\S/u;

/**
 * 선택한 글의 종류: 공백 없는 짧은 글은 단어, 한 문장(상한 이하)은 문장, 그 밖은 문단.
 * 약어 뒤 마침표("Dr. Smith")는 문장 끝으로 보므로 문단이 된다(번역만 제공).
 */
export function classifyText(text: string): SelectionKind {
  const length = codePointLength(text);
  if (!/\s/u.test(text) && length <= WORD_MAX_CHARS) return "word";
  if (length <= SENTENCE_MAX_CHARS && !SENTENCE_BREAK.test(text)) return "sentence";
  return "paragraph";
}

/**
 * 세그먼트 글 `segmentText`의 UTF-16 구간 `[start, end)`를 선택으로 만든다.
 * 앞뒤 공백은 잘라 내고(서버는 선택 글이 원문 위치와 정확히 같아야 한다), 글자·숫자가 없으면 null.
 */
export function buildSegmentSelection(
  segmentId: string,
  segmentText: string,
  start: number,
  end: number,
  clipped: boolean,
): SegmentSelection | null {
  let from = snapToCodePointBoundary(segmentText, start, -1);
  let to = snapToCodePointBoundary(segmentText, end, 1);
  while (from < to && /\s/u.test(segmentText[from])) from++;
  while (to > from && /\s/u.test(segmentText[to - 1])) to--;
  const text = segmentText.slice(from, to);
  if (!/[\p{L}\p{N}]/u.test(text)) return null;
  return {
    segmentId,
    text,
    startOffset: toCodePointIndex(segmentText, from),
    endOffset: toCodePointIndex(segmentText, to),
    kind: classifyText(text),
    clipped,
    tooLong: codePointLength(text) > TRANSLATION_MAX_CHARS,
  };
}

/** 연속한 공백을 공백 하나로 줄이고 앞뒤 공백을 없앤다. `map[i]`는 정규화한 글자 i의 원래 UTF-16 인덱스. */
export function normalizeWithMap(text: string): { text: string; map: number[] } {
  let normalized = "";
  const map: number[] = [];
  let pendingSpace = false;
  for (let i = 0; i < text.length; i++) {
    if (/\s/u.test(text[i])) {
      pendingSpace = normalized !== "";
      continue;
    }
    if (pendingSpace) {
      normalized += " ";
      map.push(i);
      pendingSpace = false;
    }
    normalized += text[i];
    map.push(i);
  }
  return { text: normalized, map };
}

const countNonSpace = (text: string) => text.replace(/\s/gu, "").length;

/**
 * PDF 텍스트 레이어에서 고른 글을 그 페이지의 세그먼트에서 찾는다.
 * 텍스트 레이어의 줄바꿈·공백은 서버가 추출한 `original_text`와 다를 수 있어 공백을 정규화해 비교한다.
 * 같은 글이 여러 번 나오면 레이어 안의 위치 비율(`expectedRatio`, 0~1)에 가장 가까운 것을 고른다.
 * 못 찾으면 null(하이픈으로 끊긴 단어, 서버와 다르게 읽힌 글자 등).
 */
export function locateInSegments(
  selectedText: string,
  segments: { id: string; original_text: string }[],
  expectedRatio: number,
): { segmentId: string; segmentText: string; start: number; end: number } | null {
  const needle = normalizeWithMap(selectedText).text;
  if (needle === "") return null;

  const total = segments.reduce((sum, s) => sum + countNonSpace(s.original_text), 0) || 1;
  let before = 0;
  let best: { segmentId: string; segmentText: string; start: number; end: number; distance: number } | null = null;
  for (const segment of segments) {
    const { text, map } = normalizeWithMap(segment.original_text);
    for (let at = text.indexOf(needle); at !== -1; at = text.indexOf(needle, at + 1)) {
      const distance = Math.abs((before + countNonSpace(text.slice(0, at))) / total - expectedRatio);
      if (best === null || distance < best.distance) {
        best = {
          segmentId: segment.id,
          segmentText: segment.original_text,
          start: map[at],
          end: map[at + needle.length - 1] + 1,
          distance,
        };
      }
    }
    before += countNonSpace(segment.original_text);
  }
  return best;
}
