"use client";

import "pdfjs-dist/web/pdf_viewer.css";

import { ChevronLeft, ChevronRight, Languages } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { ReadingFooter } from "@/components/reader/reading-footer";
import { SegmentTranslation } from "@/components/reader/segment-translation";
import { SelectionActions } from "@/components/reader/selection-actions";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { AnalysisController } from "@/hooks/use-analysis";
import type { FullTranslationController } from "@/hooks/use-full-translation";
import { useMarkActivation } from "@/hooks/use-mark-activation";
import type { ReaderNotes } from "@/hooks/use-reader-notes";
import type { ReadingProgress } from "@/hooks/use-reading-progress";
import type { SegmentsState } from "@/hooks/use-segments";
import { useTextSelection } from "@/hooks/use-text-selection";
import { fetchDocumentFile, type DocumentRead } from "@/lib/api/documents";
import { paintLayerHighlights, type LayerHighlight } from "@/lib/highlight-dom";
import { annotationRange, pageRatio } from "@/lib/highlight-ranges";
import { loadPdfjs } from "@/lib/pdfjs";
import { resolvePdfSelection } from "@/lib/selection-dom";

type PdfDocument = import("pdfjs-dist").PDFDocumentProxy;
type LoadState = { phase: "loading" } | { phase: "error" } | { phase: "ready"; pdf: PdfDocument };

/** 화면 폭에 맞추되 너무 커지지 않게 하는 상한(PDF 포인트 폭 대비 배율) */
const MAX_SCALE = 2;

interface PdfReaderProps {
  document: DocumentRead;
  progress: ReadingProgress;
  segments: SegmentsState;
  analysis: AnalysisController;
  translation: FullTranslationController;
  notes: ReaderNotes;
}

/**
 * PDF 원본(`/file`)을 PDF.js로 한 페이지씩 그린다. 캔버스 위에 텍스트 레이어를 얹어 글자를 선택할 수 있다.
 * 위치는 페이지 번호로 저장·복원한다. 선택한 글은 그 페이지의 세그먼트에서 찾아 분석 패널로 보내거나 하이라이트·메모로 저장하고,
 * 저장한 주석은 텍스트 레이어에서 선택 원문을 찾아 칠한다. 문단 번역은 페이지 아래의 문단 목록에 보여 준다(PDF는 캔버스라 문단 사이에 끼울 수 없다).
 * 메모 목록에서 넘어왔으면 저장된 페이지 대신 그 주석이 있는 페이지에서 시작한다.
 */
export function PdfReader({ document: doc, progress, segments, analysis, translation, notes }: PdfReaderProps) {
  const [state, setState] = useState<LoadState>({ phase: "loading" });
  const [page, setPage] = useState<number | null>(null);
  const [width, setWidth] = useState(0);
  const holderRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const textRef = useRef<HTMLDivElement>(null);
  const [pageSize, setPageSize] = useState<{ width: number; height: number; scale: number } | null>(null);
  // 텍스트 레이어를 새로 그릴 때마다 올려, 그 위에 주석을 다시 칠하게 한다. 페이지를 옮긴 직후 옛 레이어에는 칠하지 않도록 그린 페이지를 함께 둔다.
  const [layerRendered, setLayerRendered] = useState<{ page: number; version: number } | null>(null);
  const scrolledToRef = useRef<string | null>(null);
  const markActivation = useMarkActivation(notes);
  const { focus } = notes;
  const focusId = focus.state === "found" ? focus.annotationId : null;
  const focusPage = focus.state === "found" ? focus.pageNumber : null;
  const pageSegments = useMemo(
    () => segments.segments.filter((segment) => segment.page_number === page),
    [segments.segments, page],
  );
  // "이 페이지만 번역": 이 페이지 문단을 한꺼번에 열고 닫는다. 열 때 번역이 없는 문단만 번역을 요청한다.
  const pageTranslationOpen = pageSegments.length > 0 && pageSegments.every((segment) => translation.isOpen(segment.id));
  const togglePageTranslation = () => {
    translation.setOpen(
      pageSegments.map((segment) => segment.id),
      !pageTranslationOpen,
    );
    if (pageTranslationOpen) return;
    const missing = pageSegments.filter((segment) => !segment.translation).map((segment) => segment.id);
    // 전체 번역이 진행 중이면 그 작업이 이 문단들도 번역하므로 새로 요청하지 않는다.
    if (missing.length > 0 && translation.status?.status !== "RUNNING") translation.start({ segmentIds: missing });
  };
  const { selection, dismiss } = useTextSelection((range, current) =>
    textRef.current ? resolvePdfSelection(range, current.toString(), textRef.current, pageSegments) : null,
  );
  const highlights = useMemo<LayerHighlight[]>(() => {
    const byId = new Map(pageSegments.map((segment) => [segment.id, segment]));
    return notes.annotations.items.flatMap((annotation) => {
      const segment = annotation.segment_id ? byId.get(annotation.segment_id) : undefined;
      const range = segment && annotationRange(annotation, segment.original_text);
      if (!segment || !range || !annotation.selected_text) return [];
      return [
        {
          id: annotation.id,
          color: range.color,
          hasNote: range.hasNote,
          text: annotation.selected_text,
          ratio: pageRatio(pageSegments, segment.id, range.start),
        },
      ];
    });
  }, [notes.annotations.items, pageSegments]);

  useEffect(() => {
    let cancelled = false;
    let loadedPdf: PdfDocument | undefined;
    (async () => {
      try {
        const [pdfjs, data] = await Promise.all([loadPdfjs(), fetchDocumentFile(doc.id)]);
        const pdf = await pdfjs.getDocument({ data: new Uint8Array(data) }).promise;
        if (cancelled) return void pdf.loadingTask.destroy();
        loadedPdf = pdf;
        setState({ phase: "ready", pdf });
      } catch {
        if (!cancelled) setState({ phase: "error" });
      }
    })();
    return () => {
      cancelled = true;
      void loadedPdf?.loadingTask.destroy();
    };
  }, [doc.id]);

  const pdf = state.phase === "ready" ? state.pdf : null;
  const numPages = pdf?.numPages ?? 0;

  // 저장된 페이지가 읽혀 오면 그 페이지에서 시작한다(문서보다 큰 값이면 마지막 페이지).
  // 메모 목록에서 주석으로 넘어왔으면 그 주석이 있는 페이지에서 시작한다(주석을 읽어 올 때까지 기다린다).
  useEffect(() => {
    if (!pdf || !progress.loaded || page !== null || focus.state === "pending") return;
    const saved = progress.initial?.type === "pdf" ? progress.initial.page : 1;
    const start = focus.state === "found" && focus.pageNumber ? focus.pageNumber : saved;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 문서와 저장된 위치가 모두 준비된 시점에 한 번 정한다
    setPage(Math.min(Math.max(start, 1), pdf.numPages));
  }, [pdf, progress.loaded, progress.initial, page, focus]);

  // 같은 독서 화면이 캐시되어 다시 쓰일 때 다른 주석(다른 페이지)으로 넘어오면 그 페이지로 옮긴다.
  useEffect(() => {
    if (!pdf || !focusPage) return;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 메모 목록이 가리킨 페이지로 이동한다
    setPage(Math.min(Math.max(focusPage, 1), pdf.numPages));
  }, [pdf, focusPage, focusId]);

  const showing = pdf !== null && page !== null;
  useEffect(() => {
    const holder = holderRef.current;
    if (!showing || !holder) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(holder);
    return () => observer.disconnect();
  }, [showing]);

  const { save } = progress;
  useEffect(() => {
    if (page !== null) save({ type: "pdf", page });
  }, [page, save]);

  // 현재 페이지를 캔버스에 그리고, 그 위에 선택 가능한 텍스트 레이어를 만든다.
  useEffect(() => {
    const canvas = canvasRef.current;
    const textDiv = textRef.current;
    if (!pdf || page === null || !canvas || !textDiv || width === 0) return;
    let cancelled = false;
    let renderTask: { cancel: () => void; promise: Promise<unknown> } | undefined;
    let textLayer: { cancel: () => void } | undefined;

    (async () => {
      try {
        const [pdfjs, pdfPage] = await Promise.all([loadPdfjs(), pdf.getPage(page)]);
        if (cancelled) return;
        const base = pdfPage.getViewport({ scale: 1 });
        const scale = Math.min(width / base.width, MAX_SCALE);
        const viewport = pdfPage.getViewport({ scale });
        const ratio = window.devicePixelRatio || 1;

        canvas.width = Math.floor(viewport.width * ratio);
        canvas.height = Math.floor(viewport.height * ratio);
        setPageSize({ width: viewport.width, height: viewport.height, scale });

        renderTask = pdfPage.render({
          canvas,
          viewport,
          transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0],
        });
        textDiv.replaceChildren();
        const layer = new pdfjs.TextLayer({
          textContentSource: pdfPage.streamTextContent(),
          container: textDiv,
          viewport,
        });
        textLayer = layer;
        await Promise.all([renderTask.promise, layer.render()]);
        if (!cancelled) setLayerRendered((prev) => ({ page, version: (prev?.version ?? 0) + 1 }));
      } catch {
        // 취소된 렌더링이거나 한 페이지를 그리지 못한 경우: 다른 페이지로 이동해도 읽을 수 있다.
      }
    })();

    return () => {
      cancelled = true;
      renderTask?.cancel();
      textLayer?.cancel();
    };
  }, [pdf, page, width]);

  // 그려진 텍스트 레이어 위에 이 페이지의 주석을 칠한다.
  useEffect(() => {
    const layer = textRef.current;
    if (!layer || layerRendered?.page !== page) return;
    paintLayerHighlights(layer, highlights);
    if (focusId) {
      for (const mark of layer.querySelectorAll<HTMLElement>(`mark[data-annotation-ids~="${focusId}"]`)) mark.dataset.focused = "true";
    }
  }, [layerRendered, page, highlights, focusId]);

  // 메모 목록에서 넘어온 주석으로 한 번 스크롤한다. 가야 할 주석이 바뀌거나 화면이 다시 보일 때(정리 함수가 돌 때) 다시 이동한다.
  useEffect(() => () => void (scrolledToRef.current = null), [focusId]);
  useEffect(() => {
    const layer = textRef.current;
    if (!layer || !focusId || layerRendered?.page !== page || scrolledToRef.current === focusId) return;
    const mark = layer.querySelector<HTMLElement>(`mark[data-annotation-ids~="${focusId}"]`);
    if (!mark) return;
    scrolledToRef.current = focusId;
    mark.scrollIntoView?.({ block: "center" });
    // 라우터가 화면을 전환한 직후 스크롤을 맨 위로 되돌리는 경우가 있어 한 프레임 뒤에 한 번 더 맞춘다.
    requestAnimationFrame(() => mark.isConnected && mark.scrollIntoView?.({ block: "center" }));
  }, [layerRendered, page, focusId, highlights]);

  if (state.phase === "error") {
    return (
      <p role="alert" className="text-sm text-destructive">
        PDF 원본을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.
      </p>
    );
  }
  if (!pdf || page === null) {
    return (
      <p role="status" className="text-sm text-muted-foreground">
        PDF를 불러오는 중입니다…
      </p>
    );
  }

  function goTo(next: number) {
    setPage(Math.min(Math.max(next, 1), numPages));
  }

  function handleJump(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = Number(new FormData(event.currentTarget).get("page"));
    if (Number.isInteger(value)) goTo(value);
  }

  return (
    <>
      <div ref={holderRef} className="w-full">
        <div
          className="relative mx-auto overflow-hidden rounded-sm border bg-white shadow-sm"
          style={{
            width: pageSize?.width,
            height: pageSize?.height,
            ["--total-scale-factor" as string]: pageSize?.scale,
          }}
        >
          <canvas ref={canvasRef} className="block size-full" style={{ width: "100%", height: "100%" }} />
          <div ref={textRef} className="textLayer" {...markActivation} />
        </div>
      </div>
      {selection && <SelectionActions selection={selection} analysis={analysis} notes={notes} dismiss={dismiss} />}
      {pageSegments.length > 0 &&
        (translation.showAll || pageSegments.some((segment) => segment.translation || translation.isOpen(segment.id))) && (
        <section aria-label="이 페이지의 문단 번역" className="mt-4 flex flex-col gap-4 pb-8">
          <h2 className="text-sm font-semibold">이 페이지의 문단 번역</h2>
          {pageSegments.map((segment) => (
            <div key={segment.id} className="flex flex-col gap-2">
              <p className="line-clamp-4 text-sm text-muted-foreground [overflow-wrap:anywhere]">{segment.original_text}</p>
              <SegmentTranslation segment={segment} translation={translation} />
            </div>
          ))}
        </section>
      )}
      <ReadingFooter percent={page / numPages}>
        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="outline"
            aria-label="이전 페이지"
            disabled={page <= 1}
            onClick={() => goTo(page - 1)}
            className="size-11"
          >
            <ChevronLeft aria-hidden className="size-5" />
          </Button>
          <form onSubmit={handleJump} className="flex items-center gap-1.5 text-sm">
            <Input
              key={page}
              name="page"
              type="number"
              inputMode="numeric"
              min={1}
              max={numPages}
              defaultValue={page}
              aria-label="페이지 번호"
              className="h-11 w-16 text-center"
            />
            <span className="whitespace-nowrap text-muted-foreground">/ {numPages}</span>
          </form>
          <Button
            type="button"
            variant="outline"
            aria-label="다음 페이지"
            disabled={page >= numPages}
            onClick={() => goTo(page + 1)}
            className="size-11"
          >
            <ChevronRight aria-hidden className="size-5" />
          </Button>
        </div>
        {pageSegments.length > 0 && (
          <Button
            type="button"
            variant={pageTranslationOpen ? "secondary" : "outline"}
            aria-pressed={pageTranslationOpen}
            disabled={translation.status === null || translation.requesting}
            onClick={togglePageTranslation}
            className="h-11 px-3"
          >
            <Languages aria-hidden className="size-4" />이 페이지만 번역
          </Button>
        )}
      </ReadingFooter>
    </>
  );
}
