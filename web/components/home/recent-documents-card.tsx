"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { listRecentDocuments, type DocumentRead } from "@/lib/api/documents";
import { STATUS_LABELS, TYPE_LABELS } from "@/lib/document-display";

type Load = { phase: "loading" } | { phase: "error" } | { phase: "ready"; documents: DocumentRead[] };

/** 홈의 "최근 읽은 문서" 카드. 목록을 읽지 못해도 이 카드만 오류를 보이고 홈의 나머지는 그대로다. */
export function RecentDocumentsCard() {
  const [load, setLoad] = useState<Load>({ phase: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 마운트·다시 시도 때 최근 읽은 문서를 읽는다
    setLoad({ phase: "loading" });
    listRecentDocuments().then(
      (documents) => {
        if (active) setLoad({ phase: "ready", documents });
      },
      () => {
        if (active) setLoad({ phase: "error" });
      },
    );
    return () => {
      active = false;
    };
  }, [attempt]);

  return (
    <section aria-labelledby="recent-documents-heading" className="rounded-xl border bg-card p-5 text-card-foreground">
      <h2 id="recent-documents-heading" className="text-base font-semibold">
        최근 읽은 문서
      </h2>
      {load.phase === "loading" && (
        <p role="status" className="mt-2 text-sm text-muted-foreground">
          최근 읽은 문서를 확인하는 중입니다…
        </p>
      )}
      {load.phase === "error" && (
        <div role="alert" className="mt-2 flex flex-col items-start gap-3">
          <p className="text-sm text-destructive">최근 읽은 문서를 불러오지 못했습니다.</p>
          <Button type="button" variant="outline" className="h-11 px-4" onClick={() => setAttempt((n) => n + 1)}>
            다시 시도
          </Button>
        </div>
      )}
      {load.phase === "ready" && load.documents.length === 0 && <p className="mt-2 text-sm text-muted-foreground">아직 읽은 문서가 없습니다.</p>}
      {load.phase === "ready" && load.documents.length > 0 && (
        <ul className="mt-2 flex flex-col">
          {load.documents.map((document) => (
            <li key={document.id}>
              <Link href={`/documents/${document.id}`} className="flex min-h-11 flex-col justify-center gap-0.5 py-1 hover:underline">
                <span className="text-sm font-medium [overflow-wrap:anywhere]">{document.title}</span>
                <span className="text-xs text-muted-foreground">
                  {TYPE_LABELS[document.document_type] ?? document.document_type} · {STATUS_LABELS[document.status] ?? document.status}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
