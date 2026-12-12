import type { ReactNode } from "react";

/** 독서 화면 하단의 진행률 막대. 모바일에서는 하단 탭 위에 붙는다. */
export function ReadingFooter({ percent, children }: { percent: number; children?: ReactNode }) {
  const value = Math.round(Math.min(Math.max(percent, 0), 1) * 100);
  return (
    <div className="sticky bottom-[calc(3.5rem+env(safe-area-inset-bottom))] z-[5] -mx-4 border-t bg-background/95 px-4 py-2 backdrop-blur md:bottom-0 md:-mx-10 md:px-10 lg:mr-0 lg:pr-0">
      <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-x-4 gap-y-2">
        {children}
        <div className="flex min-w-32 flex-1 items-center gap-3">
          <div
            role="progressbar"
            aria-label="문서 진행률"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={value}
            className="h-2 flex-1 overflow-hidden rounded-full bg-muted"
          >
            <div className="h-full bg-primary" style={{ width: `${value}%` }} />
          </div>
          <span className="w-10 text-right text-sm tabular-nums text-muted-foreground">{value}%</span>
        </div>
      </div>
    </div>
  );
}
