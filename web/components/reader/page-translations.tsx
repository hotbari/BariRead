"use client";

import { SegmentTranslation, segmentStyle } from "@/components/reader/segment-translation";
import type { FullTranslationController } from "@/hooks/use-full-translation";
import type { SegmentRead } from "@/lib/api/documents";
import { cn } from "@/lib/utils";

/** PDF 한 페이지의 문단 원문과 번역 목록. 모바일에서는 페이지 아래, PC에서는 우측 패널에 놓는다. */
export function PageTranslations({
  segments,
  translation,
  className,
}: {
  segments: SegmentRead[];
  translation: FullTranslationController;
  className?: string;
}) {
  return (
    <section aria-label="이 페이지의 문단 번역" className={cn("flex flex-col gap-4", className)}>
      <h2 className="text-sm font-semibold">이 페이지의 문단 번역</h2>
      {segments.map((segment) => (
        <div key={segment.id} className="flex flex-col gap-2">
          <p className={cn("line-clamp-4 text-sm text-muted-foreground [overflow-wrap:anywhere]", segmentStyle(segment))}>{segment.original_text}</p>
          <SegmentTranslation segment={segment} translation={translation} />
        </div>
      ))}
    </section>
  );
}
