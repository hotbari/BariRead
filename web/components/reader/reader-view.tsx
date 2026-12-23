"use client";

import { ArrowLeft, NotebookText } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { AnalysisPanel } from "@/components/reader/analysis-panel";
import { AnnotationSheet } from "@/components/reader/annotation-sheet";
import { PdfReader } from "@/components/reader/pdf-reader";
import { TranslationToolbar } from "@/components/reader/translation-toolbar";
import { WebReader } from "@/components/reader/web-reader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useAnalysis } from "@/hooks/use-analysis";
import { useFullTranslation } from "@/hooks/use-full-translation";
import { useIsDesktop } from "@/hooks/use-is-desktop";
import { useReaderNotes } from "@/hooks/use-reader-notes";
import { useReadingProgress } from "@/hooks/use-reading-progress";
import { useSegments } from "@/hooks/use-segments";
import { useVisiblePolling } from "@/hooks/use-visible-polling";
import { ApiError } from "@/lib/api/client";
import { getDocument, type DocumentRead } from "@/lib/api/documents";
import { isProcessing, STATUS_LABELS, TYPE_LABELS } from "@/lib/document-display";
import { cn } from "@/lib/utils";

const POLL_INTERVAL_MS = 5000;

type Load = { phase: "loading" } | { phase: "missing" } | { phase: "error" } | { phase: "ready"; document: DocumentRead };

/** `focusAnnotationId`: 메모 목록에서 눌러 넘어온 주석. 있으면 저장된 독서 위치 대신 그 주석 위치로 연다. */
export function ReaderView({ documentId, focusAnnotationId = null }: { documentId: string; focusAnnotationId?: string | null }) {
  const [load, setLoad] = useState<Load>({ phase: "loading" });

  useEffect(() => {
    let cancelled = false;
    getDocument(documentId).then(
      (document) => !cancelled && setLoad({ phase: "ready", document }),
      (error: unknown) => {
        if (!cancelled) setLoad({ phase: error instanceof ApiError && error.status === 404 ? "missing" : "error" });
      },
    );
    return () => {
      cancelled = true;
    };
  }, [documentId]);

  const document = load.phase === "ready" ? load.document : null;
  // 본문 추출이 끝나기 전에는 문서 상태를 다시 읽어, 처리가 끝나면 화면이 스스로 바뀌게 한다.
  const refresh = useCallback(() => {
    getDocument(documentId).then((next) => setLoad({ phase: "ready", document: next }), () => {});
  }, [documentId]);
  useVisiblePolling(document !== null && isProcessing(document), refresh, POLL_INTERVAL_MS);

  if (load.phase === "loading") {
    return (
      <p role="status" className="text-sm text-muted-foreground">
        문서를 불러오는 중입니다…
      </p>
    );
  }
  if (!document) {
    return (
      <div role="alert" className="flex flex-col items-start gap-2">
        <p className="text-sm text-destructive">
          {load.phase === "missing" ? "문서를 찾을 수 없습니다." : "문서를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요."}
        </p>
        <BackLink />
      </div>
    );
  }
  return <ReaderBody document={document} focusAnnotationId={focusAnnotationId} />;
}

function BackLink() {
  return (
    <Link href="/documents" className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium underline-offset-4 hover:underline">
      <ArrowLeft aria-hidden className="size-4" />
      문서 목록
    </Link>
  );
}

function ReaderBody({ document, focusAnnotationId }: { document: DocumentRead; focusAnnotationId: string | null }) {
  const progress = useReadingProgress(document.id);
  const segments = useSegments(document);
  const analysis = useAnalysis(document.id);
  // 번역은 본문 처리가 끝난(READY) 문서만 요청할 수 있다. 상태 읽기는 번역 요청이 아니므로 열 때 한 번 한다.
  const translation = useFullTranslation(document.id, document.status === "READY", segments.reload);
  const notes = useReaderNotes(document.id, analysis, segments, focusAnnotationId);
  const sheetOpen = analysis.state.phase !== "idle" || notes.editor !== null;
  // PC에서 PDF의 문단 번역은 원문 옆 우측 패널의 "번역" 탭에 놓는다. 글을 고르거나 메모를 열면 "분석" 탭으로, 번역을 켜면 "번역" 탭으로 옮긴다.
  const isPdf = document.document_type === "PDF";
  const desktop = useIsDesktop();
  // 펼친 문단이 하나라도 있으면(전체 번역 보기나 "이 페이지만 번역") 번역 탭으로 옮길 근거가 된다.
  const translationOpen = translation.showAll || segments.segments.some((segment) => translation.isOpen(segment.id));
  const sideTabs = isPdf && desktop && (translationOpen || segments.segments.some((segment) => segment.translation));
  const [sideTab, setSideTab] = useState<"translation" | "analysis">("analysis");
  const [translationSlot, setTranslationSlot] = useState<HTMLDivElement | null>(null);
  const analysisActive = analysis.state.phase !== "idle" || notes.editor !== null;
  // 켜지는 순간에만 탭을 옮긴다(렌더 중 상태 보정). 이후 탭은 사용자가 고른 대로 둔다.
  const [seen, setSeen] = useState({ analysisActive, translationOpen });
  if (seen.analysisActive !== analysisActive || seen.translationOpen !== translationOpen) {
    setSeen({ analysisActive, translationOpen });
    if (analysisActive && !seen.analysisActive) setSideTab("analysis");
    else if (translationOpen && !seen.translationOpen) setSideTab("translation");
  }
  const readerProps = { document, progress, segments, analysis, translation, notes };
  const sidePanel = notes.editor ? <AnnotationSheet notes={notes} /> : <AnalysisPanel controller={analysis} documentId={document.id} />;

  return (
    <div className="flex flex-col gap-4">
      <BackLink />
      <header aria-label="문서 정보" className="flex flex-col gap-3">
        <h1 className="text-xl font-semibold [overflow-wrap:anywhere]">{document.title}</h1>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="outline">{TYPE_LABELS[document.document_type] ?? document.document_type}</Badge>
          <Badge variant={document.status === "FAILED" ? "destructive" : "secondary"}>
            {STATUS_LABELS[document.status] ?? document.status}
          </Badge>
          {document.author && <span className="text-sm text-muted-foreground [overflow-wrap:anywhere]">{document.author}</span>}
        </div>
        <Link
          href={`/documents/${document.id}/notes`}
          className="inline-flex min-h-11 w-fit items-center gap-1.5 text-sm font-medium underline-offset-4 hover:underline"
        >
          <NotebookText aria-hidden className="size-4" />
          이 문서의 하이라이트·메모
        </Link>
        {notes.annotations.phase === "error" && (
          <div role="alert" className="flex flex-wrap items-center gap-2 text-sm text-destructive">
            <p>하이라이트와 메모를 불러오지 못했습니다.</p>
            <Button type="button" variant="outline" className="h-11 px-4" onClick={notes.annotations.reload}>
              다시 시도
            </Button>
          </div>
        )}
        {notes.focus.state === "missing" && (
          <p role="status" className="text-sm text-muted-foreground">
            선택한 메모의 원문 위치를 찾을 수 없습니다. 문서를 다시 처리하면서 위치가 바뀌었을 수 있습니다.
          </p>
        )}
      </header>
      {/* sticky는 부모 블록 안에서만 붙으므로 header 밖에 둔다. 스크롤해도 번역 토글과 진행 상황이 보인다. */}
      {document.status === "READY" && (
        <div className="sticky top-0 z-10 -mx-4 border-b bg-background/95 px-4 py-2 backdrop-blur md:-mx-10 md:px-10">
          <TranslationToolbar translation={translation} />
        </div>
      )}
      {/* PC: 원문 중앙 + 우측 분석 패널(좌측 목차는 아직 없다). 모바일: 패널은 하단 시트로 뜨므로 시트 높이만큼 아래 여백을 둬 선택한 글을 시트 위로 올릴 수 있게 한다. */}
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <article aria-label="원문" className={sheetOpen ? "min-w-0 max-lg:pb-[50dvh]" : "min-w-0"}>
          {isPdf ? <PdfReader {...readerProps} translationSlot={sideTabs ? translationSlot : null} /> : <WebReader {...readerProps} />}
        </article>
        {/* 하이라이트·메모 시트와 분석 패널은 같은 자리를 쓰므로 한 번에 하나만 보인다(시트를 열 때 분석 패널은 닫힌다). */}
        {sideTabs ? (
          <div className="flex flex-col gap-3 lg:sticky lg:top-10 lg:max-h-[calc(100dvh-5rem)] lg:self-start lg:overflow-y-auto lg:[&_aside]:static lg:[&_aside]:max-h-none">
            <div role="tablist" aria-label="우측 패널" className="flex gap-1 rounded-lg bg-muted p-1">
              {(["translation", "analysis"] as const).map((tab) => (
                <button
                  key={tab}
                  type="button"
                  role="tab"
                  id={`side-tab-${tab}`}
                  aria-selected={sideTab === tab}
                  aria-controls={`side-pane-${tab}`}
                  onClick={() => setSideTab(tab)}
                  className={cn(
                    "min-h-11 flex-1 rounded-md px-3 text-sm font-medium",
                    sideTab === tab ? "bg-background shadow-sm" : "text-muted-foreground",
                  )}
                >
                  {tab === "translation" ? "번역" : "분석·메모"}
                </button>
              ))}
            </div>
            <div
              role="tabpanel"
              id="side-pane-translation"
              aria-labelledby="side-tab-translation"
              ref={setTranslationSlot}
              hidden={sideTab !== "translation"}
              className="empty:before:text-sm empty:before:text-muted-foreground empty:before:content-['이_페이지에는_번역된_문단이_없습니다.']"
            />
            <div role="tabpanel" id="side-pane-analysis" aria-labelledby="side-tab-analysis" hidden={sideTab !== "analysis"}>
              {sidePanel}
            </div>
          </div>
        ) : (
          sidePanel
        )}
      </div>
    </div>
  );
}
