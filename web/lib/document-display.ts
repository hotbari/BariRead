import { ApiError } from "@/lib/api/client";
import {
  DuplicateDocumentError,
  FileTooLargeError,
  UnsupportedDocumentError,
  type DocumentRead,
} from "@/lib/api/documents";

export const STATUS_LABELS: Record<string, string> = {
  UPLOADED: "업로드됨",
  PROCESSING: "분석 중",
  READY: "읽을 수 있음",
  FAILED: "분석 실패",
};

export const TYPE_LABELS: Record<string, string> = { PDF: "PDF", WEB: "웹" };

/** 본문 추출이 끝나지 않은 문서(목록·독서 화면이 주기적으로 다시 읽는다) */
export function isProcessing(document: Pick<DocumentRead, "status">): boolean {
  return document.status === "UPLOADED" || document.status === "PROCESSING";
}

export function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("ko-KR", { dateStyle: "medium" }).format(date);
}

export interface CreateErrorInfo {
  message: string;
  /** 중복 등록이면 기존 문서 id */
  duplicateOf?: string;
}

/** 등록 실패를 사용자에게 보여 줄 한국어 문구로 바꾼다. */
export function describeCreateError(error: unknown): CreateErrorInfo {
  if (error instanceof DuplicateDocumentError) {
    return { message: "이미 등록한 문서입니다.", duplicateOf: error.documentId };
  }
  if (error instanceof FileTooLargeError) {
    return { message: "파일이 너무 큽니다. 더 작은 PDF 파일을 선택해 주세요." };
  }
  if (error instanceof UnsupportedDocumentError) {
    return { message: "PDF 파일만 등록할 수 있습니다. 선택한 파일이 PDF가 아니거나 손상되었습니다." };
  }
  if (error instanceof ApiError && error.status === 422) {
    return { message: "입력한 내용을 확인해 주세요. 웹 주소는 http 또는 https로 시작해야 합니다." };
  }
  return { message: "문서를 등록하지 못했습니다. 잠시 후 다시 시도해 주세요." };
}
