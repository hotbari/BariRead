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

export interface FailureInfo {
  /** 사용자에게 보여 줄 실패 사유 */
  reason: string;
  /** 브라우저에서 PDF로 저장해 올리면 읽을 수 있는 실패(사이트가 수집을 막았거나 로그인이 필요한 경우 등) */
  pdfFallback: boolean;
}

const FAILURE_REASONS: Record<string, FailureInfo> = {
  ROBOTS_DISALLOWED: { reason: "이 사이트는 자동으로 글을 가져가는 것을 막고 있습니다.", pdfFallback: true },
  FETCH_HTTP_ERROR: { reason: "페이지를 열 수 없었습니다. 로그인이 필요하거나 접근이 제한된 페이지일 수 있습니다.", pdfFallback: true },
  WEB_NO_CONTENT: { reason: "페이지에서 본문을 찾지 못했습니다. 화면을 그리는 방식 때문에 글을 읽어 오지 못하는 사이트일 수 있습니다.", pdfFallback: true },
  URL_BLOCKED: { reason: "내부망 주소처럼 가져올 수 없는 주소입니다.", pdfFallback: false },
  FETCH_TIMEOUT: { reason: "사이트가 제때 응답하지 않았습니다. 잠시 후 다시 등록해 주세요.", pdfFallback: false },
  FETCH_FAILED: { reason: "사이트에 연결하지 못했습니다. 주소가 맞는지 확인해 주세요.", pdfFallback: false },
  TOO_MANY_REDIRECTS: { reason: "페이지가 너무 여러 번 다른 주소로 넘어가 가져오지 못했습니다.", pdfFallback: false },
  RESPONSE_TOO_LARGE: { reason: "페이지가 너무 커서 가져오지 못했습니다.", pdfFallback: false },
  UNSUPPORTED_CONTENT_TYPE: { reason: "웹 페이지(HTML)가 아니어서 읽을 수 없습니다.", pdfFallback: false },
  PDF_ENCRYPTED: { reason: "암호가 걸린 PDF입니다. 암호를 해제한 파일을 올려 주세요.", pdfFallback: false },
  PDF_INVALID: { reason: "PDF 파일을 열 수 없습니다. 손상된 파일일 수 있습니다.", pdfFallback: false },
  PDF_NO_TEXT: { reason: "PDF에 글자 정보가 없습니다(스캔본 등). 글자를 선택할 수 있는 PDF만 읽을 수 있습니다.", pdfFallback: false },
  PDF_TOO_LARGE: { reason: "PDF가 너무 커서 분석하지 못했습니다.", pdfFallback: false },
};

/** 분석 실패 사유 코드를 사용자 문구로 바꾼다. 모르는 코드는 일반 문구로 둔다. */
export function describeFailure(code: string | null | undefined): FailureInfo {
  return (code && FAILURE_REASONS[code]) || { reason: "문서 분석에 실패했습니다. 삭제한 뒤 다시 등록해 주세요.", pdfFallback: false };
}
