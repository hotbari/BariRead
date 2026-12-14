// AGPL-3.0 제13조: 사용자가 서비스 화면에서 소스 저장소로 갈 수 있게 한다(README 라이선스 절).
export const SOURCE_REPOSITORY_URL = "https://github.com/hotbari/BariRead";

export function SourceLink({ className }: { className?: string }) {
  return (
    <p className={className}>
      <a
        href={SOURCE_REPOSITORY_URL}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex min-h-11 items-center text-xs text-muted-foreground underline underline-offset-4 outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
      >
        소스 코드 (AGPL-3.0)
      </a>
    </p>
  );
}
