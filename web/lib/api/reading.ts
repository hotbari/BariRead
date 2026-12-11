import { apiFetch } from "@/lib/api/client";

/** 웹 아티클: 화면 상단에 걸친 세그먼트와 그 안에서 지나온 비율(0~1) */
export interface WebPosition {
  type: "web";
  segment_index: number;
  offset_ratio: number;
}

/** PDF: 1부터 시작하는 페이지 번호 */
export interface PdfPosition {
  type: "pdf";
  page: number;
}

export type ReadingPosition = WebPosition | PdfPosition;

export interface ReadingSessionRead {
  id: string;
  document_id: string;
  started_at: string;
  ended_at: string | null;
  last_position: Record<string, unknown> | null;
}

/** 서버가 돌려준 JSON 객체를 위치로 좁힌다. 알 수 없는 모양이면 null. */
export function parseReadingPosition(value: unknown): ReadingPosition | null {
  if (typeof value !== "object" || value === null) return null;
  const v = value as Record<string, unknown>;
  if (v.type === "web" && Number.isInteger(v.segment_index) && typeof v.offset_ratio === "number") {
    return {
      type: "web",
      segment_index: v.segment_index as number,
      offset_ratio: Math.min(Math.max(v.offset_ratio, 0), 1),
    };
  }
  if (v.type === "pdf" && Number.isInteger(v.page) && (v.page as number) >= 1) {
    return { type: "pdf", page: v.page as number };
  }
  return null;
}

export async function getReadingPosition(documentId: string): Promise<ReadingPosition | null> {
  const { last_position } = await apiFetch<{ last_position: Record<string, unknown> | null }>(
    `/documents/${documentId}/reading-position`,
  );
  return parseReadingPosition(last_position);
}

export function createReadingSession(documentId: string): Promise<ReadingSessionRead> {
  return apiFetch<ReadingSessionRead>("/reading-sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ document_id: documentId }),
  });
}

export function updateReadingSession(
  sessionId: string,
  lastPosition: ReadingPosition,
): Promise<ReadingSessionRead> {
  return apiFetch<ReadingSessionRead>(`/reading-sessions/${sessionId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ last_position: lastPosition }),
  });
}
