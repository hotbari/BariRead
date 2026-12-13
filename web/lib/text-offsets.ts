/**
 * 서버(파이썬)의 오프셋은 유니코드 코드 포인트 기준이고, JavaScript 문자열 인덱스·`Selection`/`Range`의 offset은
 * UTF-16 코드 유닛 기준이다. BMP 밖 글자(이모지, 일부 CJK 확장 문자)는 코드 유닛 2개(서로게이트 쌍)라서 둘이 어긋난다.
 * 서버에 보내는 오프셋은 모두 이 파일의 함수로 바꾼다.
 */

const isHighSurrogate = (code: number) => code >= 0xd800 && code <= 0xdbff;
const isLowSurrogate = (code: number) => code >= 0xdc00 && code <= 0xdfff;

/** `text`의 UTF-16 인덱스를 코드 포인트 인덱스로 바꾼다. 서로게이트 쌍 한가운데면 그 쌍 앞으로 본다. */
export function toCodePointIndex(text: string, utf16Index: number): number {
  const end = snapToCodePointBoundary(text, Math.min(Math.max(utf16Index, 0), text.length), -1);
  let count = 0;
  for (let i = 0; i < end; i++) {
    if (isHighSurrogate(text.charCodeAt(i)) && isLowSurrogate(text.charCodeAt(i + 1))) i++;
    count++;
  }
  return count;
}

/** UTF-16 인덱스가 서로게이트 쌍 한가운데면 그 쌍의 앞(`direction` -1) 또는 뒤(+1) 경계로 옮긴다. */
export function snapToCodePointBoundary(text: string, utf16Index: number, direction: -1 | 1): number {
  if (
    utf16Index > 0 &&
    utf16Index < text.length &&
    isHighSurrogate(text.charCodeAt(utf16Index - 1)) &&
    isLowSurrogate(text.charCodeAt(utf16Index))
  ) {
    return utf16Index + (direction === -1 ? -1 : 1);
  }
  return utf16Index;
}

/** 문자열의 코드 포인트 수(파이썬 `len`) */
export function codePointLength(text: string): number {
  return toCodePointIndex(text, text.length);
}

/** `text`의 코드 포인트 인덱스를 UTF-16 인덱스로 바꾼다(`toCodePointIndex`의 역). 글 길이를 넘으면 글 끝으로 본다. */
export function toUtf16Index(text: string, codePointIndex: number): number {
  let index = 0;
  for (let count = 0; count < codePointIndex && index < text.length; count++) {
    index += isHighSurrogate(text.charCodeAt(index)) && isLowSurrogate(text.charCodeAt(index + 1)) ? 2 : 1;
  }
  return index;
}
