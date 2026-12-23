"use client";

import { FileText, Loader } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { PdfFallbackGuide } from "@/components/documents/pdf-fallback-guide";
import type { DocumentRead } from "@/lib/api/documents";
import { describeFailure } from "@/lib/document-display";

/** 표시할 본문이 없을 때 문서 상태에 맞춰 이유를 알려 준다. */
export function ReaderEmpty({ document }: { document: DocumentRead }) {
  const { status } = document;
  const failure = status === "FAILED" ? describeFailure(document.failure_code) : null;
  const processing = status === "UPLOADED" || status === "PROCESSING";
  const Icon = processing ? Loader : FileText;
  const [title, body] =
    status === "UPLOADED"
      ? ["본문 추출을 기다리고 있습니다", "등록은 끝났고 아직 본문을 가져오지 않았습니다. 준비되면 이 화면에 자동으로 표시됩니다."]
      : status === "PROCESSING"
        ? ["본문을 분석하는 중입니다", "분석이 끝나면 이 화면에 자동으로 표시됩니다."]
        : failure
          ? ["본문을 가져오지 못했습니다", failure.reason]
          : ["표시할 본문이 없습니다", "이 문서에서 읽을 수 있는 본문을 찾지 못했습니다."];

  return (
    <div className="flex flex-col items-center gap-3 rounded-xl border border-dashed px-6 py-16 text-center">
      <Icon aria-hidden className="size-8 text-muted-foreground" />
      <h2 className="text-base font-semibold">{title}</h2>
      <p className="max-w-md text-sm text-muted-foreground">{body}</p>
      {failure?.pdfFallback && (
        <div className="w-full max-w-md">
          <OpenUploadedPdf />
        </div>
      )}
      {document.source_url && (
        <a
          href={document.source_url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex min-h-11 items-center text-sm font-medium underline underline-offset-4"
        >
          원본 페이지 열기
        </a>
      )}
      <Link
        href="/documents"
        className="inline-flex min-h-11 items-center text-sm font-medium underline underline-offset-4"
      >
        문서 목록으로
      </Link>
    </div>
  );
}

/** PDF를 올리면 새 문서의 독서 화면으로 옮긴다. 라우터는 안내가 필요할 때만 쓴다. */
function OpenUploadedPdf() {
  const router = useRouter();
  return <PdfFallbackGuide onCreated={(created) => router.push(`/documents/${created.id}`)} />;
}
