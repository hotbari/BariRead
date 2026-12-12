import { vi } from "vitest";

import { PdfReader } from "@/components/reader/pdf-reader";
import { WebReader } from "@/components/reader/web-reader";
import type { AnalysisController } from "@/hooks/use-analysis";
import type { FullTranslationController } from "@/hooks/use-full-translation";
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
  start: vi.fn(),
  refresh: vi.fn(),
  ...overrides,
});

interface HarnessProps {
  document: DocumentRead;
  progress: ReadingProgress;
  analysis?: AnalysisController;
  translation?: FullTranslationController;
}

/** `ReaderBody`처럼 `useSegments`로 세그먼트를 읽어 `WebReader`에 넘긴다(`listSegments`를 모킹해 쓴다). */
export function WebReaderHarness({ analysis = idleAnalysis(), translation = idleTranslation(), ...rest }: HarnessProps) {
  const segments = useSegments(rest.document);
  return <WebReader {...rest} segments={segments} analysis={analysis} translation={translation} />;
}

export function PdfReaderHarness({
  analysis = idleAnalysis(),
  translation = idleTranslation(),
  segments = [],
  ...rest
}: HarnessProps & { segments?: SegmentRead[] }) {
  const state: SegmentsState = { segments, phase: "done", reload: vi.fn() };
  return <PdfReader {...rest} segments={state} analysis={analysis} translation={translation} />;
}
