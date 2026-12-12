"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { AnalysisPanel } from "@/components/reader/analysis-panel";
import { PdfReader } from "@/components/reader/pdf-reader";
import { TranslationToolbar } from "@/components/reader/translation-toolbar";
import { WebReader } from "@/components/reader/web-reader";
import { Badge } from "@/components/ui/badge";
import { useAnalysis } from "@/hooks/use-analysis";
import { useFullTranslation } from "@/hooks/use-full-translation";
import { useReadingProgress } from "@/hooks/use-reading-progress";
import { useSegments } from "@/hooks/use-segments";
import { useVisiblePolling } from "@/hooks/use-visible-polling";
import { ApiError } from "@/lib/api/client";
import { getDocument, type DocumentRead } from "@/lib/api/documents";
import { isProcessing, STATUS_LABELS, TYPE_LABELS } from "@/lib/document-display";

const POLL_INTERVAL_MS = 5000;

type Load = { phase: "loading" } | { phase: "missing" } | { phase: "error" } | { phase: "ready"; document: DocumentRead };

export function ReaderView({ documentId }: { documentId: string }) {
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
  return <ReaderBody document={document} />;
}

function BackLink() {
  return (
    <Link href="/documents" className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium underline-offset-4 hover:underline">
      <ArrowLeft aria-hidden className="size-4" />
      문서 목록
    </Link>
  );
}

function ReaderBody({ document }: { document: DocumentRead }) {
  const progress = useReadingProgress(document.id);
  const segments = useSegments(document);
  const analysis = useAnalysis(document.id);
  // 번역은 본문 처리가 끝난(READY) 문서만 요청할 수 있다. 상태 읽기는 번역 요청이 아니므로 열 때 한 번 한다.
  const translation = useFullTranslation(document.id, document.status === "READY", segments.reload);
  const sheetOpen = analysis.state.phase !== "idle";
  const readerProps = { document, progress, segments, analysis, translation };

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
        {document.status === "READY" && <TranslationToolbar translation={translation} />}
      </header>
      {/* PC: 원문 중앙 + 우측 분석 패널(좌측 목차는 아직 없다). 모바일: 패널은 하단 시트로 뜨므로 시트 높이만큼 아래 여백을 둬 선택한 글을 시트 위로 올릴 수 있게 한다. */}
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <article aria-label="원문" className={sheetOpen ? "min-w-0 max-lg:pb-[50dvh]" : "min-w-0"}>
          {document.document_type === "PDF" ? <PdfReader {...readerProps} /> : <WebReader {...readerProps} />}
        </article>
        <AnalysisPanel controller={analysis} documentId={document.id} />
      </div>
    </div>
  );
}
