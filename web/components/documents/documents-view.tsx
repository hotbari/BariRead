"use client";

import { FileText } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { DocumentCreateForm } from "@/components/documents/document-create-form";
import { DocumentRow } from "@/components/documents/document-row";
import { Button } from "@/components/ui/button";
import { useVisiblePolling } from "@/hooks/use-visible-polling";
import { listDocuments, type DocumentRead } from "@/lib/api/documents";
import { isProcessing } from "@/lib/document-display";

const POLL_INTERVAL_MS = 5000;

export function DocumentsView() {
  const [documents, setDocuments] = useState<DocumentRead[] | null>(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(async () => {
    try {
      setDocuments(await listDocuments());
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 마운트 시 서버 목록을 한 번 읽는다
    void load();
  }, [load]);

  // 처리 중인 문서가 있는 동안만 다시 읽는다(탭이 숨겨지면 훅이 멈춘다). 실패해도 마지막 목록은 유지한다.
  useVisiblePolling(
    documents?.some(isProcessing) ?? false,
    () => {
      listDocuments().then(setDocuments, () => {});
    },
    POLL_INTERVAL_MS,
  );

  function handleCreated(created: DocumentRead) {
    setDocuments((current) => [created, ...(current ?? [])]);
  }

  function handleUpdated(updated: DocumentRead) {
    setDocuments((current) => current?.map((d) => (d.id === updated.id ? updated : d)) ?? null);
  }

  function handleDeleted(id: string) {
    setDocuments((current) => current?.filter((d) => d.id !== id) ?? null);
  }

  return (
    <div className="mt-6 flex flex-col gap-8">
      <DocumentCreateForm onCreated={handleCreated} />

      <section aria-labelledby="list-heading">
        <h2 id="list-heading" className="text-base font-semibold">
          내 문서
        </h2>
        {documents === null && !failed && (
          <p role="status" className="mt-3 text-sm text-muted-foreground">
            문서를 불러오는 중입니다…
          </p>
        )}
        {documents === null && failed && (
          <div role="alert" className="mt-3 flex flex-col items-start gap-3">
            <p className="text-sm text-destructive">문서 목록을 불러오지 못했습니다.</p>
            <Button type="button" variant="outline" onClick={load} className="h-11 px-4">
              다시 시도
            </Button>
          </div>
        )}
        {documents?.length === 0 && (
          <div className="mt-3 flex flex-col items-center gap-3 rounded-xl border border-dashed px-6 py-12 text-center">
            <FileText aria-hidden className="size-8 text-muted-foreground" />
            <h3 className="text-base font-semibold">등록한 문서가 없습니다</h3>
            <p className="text-sm text-muted-foreground">PDF 파일이나 웹 주소를 등록하면 이곳에 목록으로 표시됩니다.</p>
          </div>
        )}
        {documents && documents.length > 0 && (
          <ul className="mt-3 flex flex-col gap-3">
            {documents.map((document) => (
              <DocumentRow
                key={document.id}
                document={document}
                onUpdated={handleUpdated}
                onDeleted={handleDeleted}
                onCreated={handleCreated}
              />
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
