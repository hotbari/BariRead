import { vi } from "vitest";

import { PdfReader } from "@/components/reader/pdf-reader";
import { WebReader } from "@/components/reader/web-reader";
import { AnnotationSheet } from "@/components/reader/annotation-sheet";
import type { AnalysisController } from "@/hooks/use-analysis";
import type { AnnotationsController } from "@/hooks/use-annotations";
import type { FullTranslationController } from "@/hooks/use-full-translation";
import { useReaderNotes, type ReaderNotes } from "@/hooks/use-reader-notes";
import type { ReadingProgress } from "@/hooks/use-reading-progress";
import { useSegments, type SegmentsState } from "@/hooks/use-segments";
import type { DocumentRead, SegmentRead } from "@/lib/api/documents";

export const idleAnalysis = (overrides: Partial<AnalysisController> = {}): AnalysisController => ({
  state: { phase: "idle" },
  run: vi.fn(),
  retry: vi.fn(),
  close: vi.fn(),
  ...overrides,
});

/** 번역을 요청한 적 없는 문서의 전체 번역 컨트롤러 */
export const idleTranslation = (overrides: Partial<FullTranslationController> = {}): FullTranslationController => ({
  status: null,
  requesting: false,
  error: null,
  showAll: false,
  isOpen: () => false,
  segmentStatus: () => undefined,
  toggleAll: vi.fn(),
  toggleSegment: vi.fn(),
  setOpen: vi.fn(),
  start: vi.fn(),
  refresh: vi.fn(),
  ...overrides,
});

/** 주석이 하나도 없는 문서의 하이라이트·메모 상태(API를 부르지 않는다) */
export const idleNotes = (overrides: Partial<ReaderNotes> = {}): ReaderNotes => {
  const annotations: AnnotationsController = {
    phase: "done",
    items: [],
    create: vi.fn(),
    update: vi.fn(),
    remove: vi.fn(),
    reload: vi.fn(),
  };
  return {
    annotations,
    editor: null,
    openDraft: vi.fn(),
    openEdit: vi.fn(),
    closeEditor: vi.fn(),
    focus: { state: "none" },
    ...overrides,
  };
};

interface HarnessProps {
  document: DocumentRead;
  progress: ReadingProgress;
  analysis?: AnalysisController;
  translation?: FullTranslationController;
  notes?: ReaderNotes;
}

/** `ReaderBody`처럼 `useSegments`로 세그먼트를 읽어 `WebReader`에 넘긴다(`listSegments`를 모킹해 쓴다). */
export function WebReaderHarness({
  analysis = idleAnalysis(),
  translation = idleTranslation(),
  notes = idleNotes(),
  ...rest
}: HarnessProps) {
  const segments = useSegments(rest.document);
  return <WebReader {...rest} segments={segments} analysis={analysis} translation={translation} notes={notes} />;
}

/**
 * `WebReaderHarness`에 진짜 `useReaderNotes`(주석 API는 테스트가 모킹)와 편집 시트를 붙인다.
 * 저장·색 변경·메모·삭제와 다시 열었을 때의 표시를 `ReaderView`와 같은 배선으로 확인한다.
 */
export function WebReaderNotesHarness({
  analysis = idleAnalysis(),
  translation = idleTranslation(),
  focusAnnotationId = null,
  ...rest
}: Omit<HarnessProps, "notes"> & { focusAnnotationId?: string | null }) {
  const segments = useSegments(rest.document);
  const notes = useReaderNotes(rest.document.id, analysis, segments, focusAnnotationId);
  return (
    <>
      <WebReader {...rest} segments={segments} analysis={analysis} translation={translation} notes={notes} />
      <AnnotationSheet notes={notes} />
    </>
  );
}

export function PdfReaderHarness({
  analysis = idleAnalysis(),
  translation = idleTranslation(),
  notes = idleNotes(),
  segments = [],
  ...rest
}: HarnessProps & { segments?: SegmentRead[]; translationSlot?: HTMLElement | null }) {
  const state: SegmentsState = { segments, phase: "done", reload: vi.fn() };
  return <PdfReader {...rest} segments={state} analysis={analysis} translation={translation} notes={notes} />;
}

/** `PdfReaderHarness`에 진짜 `useReaderNotes`와 편집 시트를 붙인다. */
export function PdfReaderNotesHarness({
  analysis = idleAnalysis(),
  translation = idleTranslation(),
  focusAnnotationId = null,
  segments = [],
  ...rest
}: Omit<HarnessProps, "notes"> & { segments?: SegmentRead[]; focusAnnotationId?: string | null }) {
  const state: SegmentsState = { segments, phase: "done", reload: vi.fn() };
  const notes = useReaderNotes(rest.document.id, analysis, state, focusAnnotationId);
  return (
    <>
      <PdfReader {...rest} segments={state} analysis={analysis} translation={translation} notes={notes} />
      <AnnotationSheet notes={notes} />
    </>
  );
}
