"use client";

import { Button } from "@/components/ui/button";
import type { FullTranslationController } from "@/hooks/use-full-translation";
import type { SegmentRead } from "@/lib/api/documents";
import { cn } from "@/lib/utils";

/** 원문 문단의 굵게·기울임을 번역문·원문 발췌에 그대로 입히는 클래스. */
export function segmentStyle(segment: SegmentRead): string {
  return cn(segment.bold && "font-semibold", segment.italic && "italic");
}

/**
 * 문단 원문 아래의 번역. 번역이 있는 문단만 문단별 열기·닫기 버튼을 둔다. 닫아도 번역은 서버에 남는다.
 * 번역 중·실패 표시는 번역을 보이는 동안(열림)에만 나타난다.
 */
export function SegmentTranslation({ segment, translation }: { segment: SegmentRead; translation: FullTranslationController }) {
  const open = translation.isOpen(segment.id);
  const state = translation.segmentStatus(segment.id);
  const running = translation.status?.status === "RUNNING";

  if (segment.translation) {
    return (
      <div className="flex flex-col items-start gap-1">
        {open && (
          <div lang="ko" className="w-full rounded-md bg-muted px-3 py-2 text-base leading-7 whitespace-pre-wrap [overflow-wrap:anywhere]">
            <span className="mb-1 block text-xs font-semibold text-muted-foreground">번역 · AI가 번역한 문장입니다</span>
            <span className={segmentStyle(segment)}>{segment.translation}</span>
          </div>
        )}
        <Button type="button" variant="ghost" aria-expanded={open} aria-label={`${segment.segment_index + 1}번째 문단 번역 ${open ? "닫기" : "보기"}`} onClick={() => translation.toggleSegment(segment.id)} className="h-11 px-3 text-xs text-muted-foreground">
          {open ? "번역 닫기" : "번역 보기"}
        </Button>
      </div>
    );
  }
  if (!open) return null;
  if (state === "FAILED") {
    return (
      <div role="alert" className="flex flex-wrap items-center gap-2 text-sm text-destructive">
        <span>이 문단은 번역하지 못했습니다.</span>
        <Button type="button" variant="outline" disabled={translation.requesting} onClick={() => translation.start({ segmentIds: [segment.id] })} className="h-11 px-3">
          다시 시도
        </Button>
      </div>
    );
  }
  if (state === "PENDING" && running) return <p className="text-xs text-muted-foreground">번역 중…</p>;
  return null;
}
