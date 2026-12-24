"use client";

import { Languages } from "lucide-react";

import { Mascot } from "@/components/mascot";
import { Button } from "@/components/ui/button";
import type { FullTranslationController } from "@/hooks/use-full-translation";
import { useIsPast } from "@/hooks/use-is-past";
import { describeAiError } from "@/lib/api/ai";
import { formatResetTime } from "@/lib/format-time";

/** 독서 화면 상단의 문단별 전체 번역 컨트롤. 기본은 원문만 보이며, 버튼을 눌러야 번역을 요청·표시한다. */
export function TranslationToolbar({ translation }: { translation: FullTranslationController }) {
  const { status, error, requesting, showAll, toggleAll, start, refresh } = translation;
  const limitPaused = status?.status === "PAUSED" && status.stop_code === "AI_DAILY_LIMIT";
  const resetPassed = useIsPast(status?.resets_at);

  const label = showAll ? "전체 번역 숨기기" : status?.status === "NOT_STARTED" ? "전체 번역" : "전체 번역 보기";
  const canContinue =
    status !== null && (status.status === "PAUSED" || status.status === "STALLED" || (status.status === "COMPLETED" && status.pending > 0));
  const percent = status && status.total > 0 ? Math.round((status.done / status.total) * 100) : 0;

  return (
    <section aria-label="전체 번역" className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          variant={showAll ? "secondary" : "outline"}
          aria-pressed={showAll}
          disabled={status === null || requesting}
          onClick={toggleAll}
          className="h-11 px-4"
        >
          <Languages aria-hidden className="size-4" />
          {label}
        </Button>
        {canContinue && (
          <Button
            type="button"
            variant="outline"
            disabled={requesting || (limitPaused && !resetPassed)}
            onClick={() => start()}
            className="h-11 px-4"
          >
            이어서 번역
          </Button>
        )}
        {status && status.status === "COMPLETED" && status.failed > 0 && (
          <Button type="button" variant="outline" disabled={requesting} onClick={() => start({ retryFailed: true })} className="h-11 px-4">
            실패한 {status.failed}개 문단 다시 번역
          </Button>
        )}
      </div>

      {status?.status === "RUNNING" && (
        <div className="flex items-center gap-3 text-sm text-muted-foreground">
          <Mascot variant="read" className="h-[26px] w-8 shrink-0" />
          <div
            role="progressbar"
            aria-label="전체 번역 진행률"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent}
            className="h-2 w-40 overflow-hidden rounded-full bg-muted"
          >
            <div className="h-full bg-primary" style={{ width: `${percent}%` }} />
          </div>
          <span>
            번역 중 {status.done}/{status.total}문단
          </span>
        </div>
      )}
      {status?.status === "COMPLETED" && (
        <p role="status" className="text-sm text-muted-foreground">
          번역 {status.done}/{status.total}문단
          {status.failed > 0 && ` · ${status.failed}개 문단은 번역하지 못했습니다.`}
        </p>
      )}
      {status?.status === "STALLED" && (
        <p role="status" className="text-sm text-muted-foreground">
          번역이 멈춘 것 같습니다({status.done}/{status.total}문단 완료). &lsquo;이어서 번역&rsquo;으로 계속할 수 있습니다.
        </p>
      )}
      {status?.status === "PAUSED" && (
        <p role="status" className="text-sm text-muted-foreground">
          {limitPaused
            ? `오늘의 AI 사용 한도에 도달해 번역이 멈췄습니다(${status.done}/${status.total}문단 완료). ${formatResetTime(status.resets_at)}에 한도가 초기화되면 '이어서 번역'으로 남은 문단을 번역합니다.`
            : `AI 서비스 문제로 번역이 멈췄습니다(${status.done}/${status.total}문단 완료). 잠시 뒤 '이어서 번역'을 눌러 주세요.`}
        </p>
      )}
      {error !== null && (
        <div role="alert" className="flex flex-wrap items-center gap-2 text-sm text-destructive">
          <span>{status === null ? "번역 상태를 불러오지 못했습니다." : describeAiError(error).message}</span>
          {status === null && (
            <Button type="button" variant="outline" onClick={refresh} className="h-11 px-4">
              다시 불러오기
            </Button>
          )}
        </div>
      )}
    </section>
  );
}
