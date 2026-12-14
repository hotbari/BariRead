import type { AnnotationColor } from "@/lib/api/annotations";

export const ANNOTATION_COLORS: AnnotationColor[] = ["YELLOW", "GREEN", "BLUE", "PINK"];

/** 색만으로 구분하지 않도록 화면 곳곳에서 색 이름을 글자로 함께 보여 준다. */
export const COLOR_LABELS: Record<AnnotationColor, string> = {
  YELLOW: "노랑",
  GREEN: "초록",
  BLUE: "파랑",
  PINK: "분홍",
};

/** 색 견본 점의 배경(Tailwind가 클래스를 찾을 수 있게 완성된 문자열로 둔다). 본문 표시 색은 `globals.css`의 `mark[data-annotation-color]`. */
export const COLOR_SWATCH: Record<AnnotationColor, string> = {
  YELLOW: "bg-yellow-300",
  GREEN: "bg-green-400",
  BLUE: "bg-sky-400",
  PINK: "bg-pink-400",
};

/** 서버가 색을 비워 둔 주석(API로 만들지 않은 옛 기록)은 노랑으로 본다. */
export const colorOf = (color: AnnotationColor | null): AnnotationColor => color ?? "YELLOW";
