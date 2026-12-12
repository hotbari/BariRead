/** 한도 초기화 같은 시각을 사용자의 시간대 기준 "12월 12일 오전 9:00" 꼴로 보여 준다. 읽을 수 없으면 빈 문자열. */
export function formatResetTime(iso: string | null | undefined): string {
  const time = iso ? Date.parse(iso) : NaN;
  if (Number.isNaN(time)) return "";
  return new Intl.DateTimeFormat("ko-KR", { month: "long", day: "numeric", hour: "numeric", minute: "2-digit" }).format(time);
}
