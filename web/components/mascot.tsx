import { cn } from "@/lib/utils";

/** 몸통 외곽선과 몸통(16×13 픽셀 격자). 표정과 장식만 종류마다 다르다. */
const OUTLINE = "M5 4h6v1h-6zM4 5h1v1h-1zM11 5h2v1h-2zM3 6h1v1h-1zM13 6h1v1h-1zM2 7h1v1h-1zM13 7h1v1h-1zM2 8h1v1h-1zM14 8h1v1h-1zM1 9h1v1h-1zM14 9h1v1h-1zM1 10h1v1h-1zM14 10h1v1h-1zM2 11h12v1h-12z";
const BODY = "M5 5h6v1h-6zM4 6h9v1h-9zM3 7h10v1h-10zM3 8h11v1h-11zM2 9h12v1h-12zM2 10h12v1h-12z";
const OPEN_EYES = "M5 7h1v1h-1zM9 7h1v1h-1zM5 8h1v1h-1zM9 8h1v1h-1z";

const VARIANTS = {
  // 안경을 쓰고 읽는 모습(로고·파비콘). 장식이 몸통 안에 있어 작은 크기에서도 실루엣이 그대로다.
  glasses: { eyes: OPEN_EYES, line: "", accent: "M4 6h3v1h-3zM8 6h3v1h-3zM4 7h1v1h-1zM6 7h3v1h-3zM10 7h1v1h-1zM4 8h1v1h-1zM6 8h1v1h-1zM8 8h1v1h-1zM10 8h1v1h-1zM4 9h3v1h-3zM8 9h3v1h-3z" },
  // 반짝이를 단 기본형(로그인 화면처럼 처음 만나는 자리)
  sparkle: { eyes: OPEN_EYES, line: "", accent: "M13 0h1v1h-1zM12 1h3v1h-3zM13 2h1v1h-1z" },
  // 책을 펴고 읽는 모습(번역 진행 중). 눈은 책을 내려다본다.
  read: { eyes: "M5 8h1v1h-1zM9 8h1v1h-1z", line: "M7 9h1v3h-1z", accent: "M4 9h3v3h-3zM8 9h3v3h-3z" },
  // 할 일이 없어 잠든 모습(빈 목록)
  sleep: { eyes: "M5 8h2v1h-2zM9 8h2v1h-2z", line: "", accent: "M12 0h4v1h-4zM14 1h1v1h-1zM13 2h1v1h-1zM12 3h4v1h-4z" },
  // 단어를 모으면 자란다(빈 단어장)
  sprout: { eyes: OPEN_EYES, line: "M8 2h1v2h-1z", accent: "M5 0h2v1h-2zM6 1h2v1h-2zM10 0h2v1h-2zM9 1h2v1h-2z" },
  // 오늘 할 복습을 끝냈다
  heart: { eyes: OPEN_EYES, line: "", accent: "M12 0h1v1h-1zM14 0h1v1h-1zM11 1h5v1h-5zM12 2h3v1h-3zM13 3h1v1h-1z" },
} as const;

export type MascotVariant = keyof typeof VARIANTS;

/**
 * 픽셀 마스코트. 장식이라 스크린리더에는 숨긴다. 크기는 정수 배율(기본 ×5)로 둬 픽셀이 번지지 않게 한다.
 * glasses는 머리 위 장식이 없으므로 몸통(14×8)만 잘라 그린다.
 */
export function Mascot({ variant, className }: { variant: MascotVariant; className?: string }) {
  const { eyes, line, accent } = VARIANTS[variant];
  return (
    <svg
      aria-hidden
      viewBox={variant === "glasses" ? "1 4 14 8" : "0 0 16 13"}
      shapeRendering="crispEdges"
      className={cn(variant === "glasses" ? "h-10 w-[70px]" : "h-[65px] w-20", className)}
    >
      <path className="fill-[#fbf7f2]" d={BODY} />
      <path className="fill-[#2a2552] dark:fill-[#8a86f0]" d={OUTLINE + line} />
      <path className="fill-[#2a2552]" d={eyes} />
      {accent && <path className="fill-[#6c68d8]" d={accent} />}
    </svg>
  );
}
