"use client";

import { ArrowLeft, MapPinOff, NotebookText } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { AnnotationCard } from "@/components/annotations/annotation-card";
import { Button } from "@/components/ui/button";
import { useAnnotations } from "@/hooks/use-annotations";
import { ApiError } from "@/lib/api/client";
import { getDocument, type DocumentRead } from "@/lib/api/documents";

type Load = { phase: "loading" } | { phase: "missing" } | { phase: "error" } | { phase: "ready"; document: DocumentRead };

function BackLink({ href, children }: { href: string; children: string }) {
  return (
    <Link href={href} className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium underline-offset-4 hover:underline">
      <ArrowLeft aria-hidden className="size-4" />
      {children}
    </Link>
  );
}

/**
 * 한 문서의 하이라이트·메모를 읽는 순서로 보여 준다: 선택 원문, 색, 메모, 수정·삭제.
 * 항목을 누르면 독서 화면의 그 위치로 가고(`/documents/{id}?annotation={id}`), 재처리로 세그먼트를 잃은 항목은
 * 목록에는 남기되 위치 이동만 "원문 위치를 찾을 수 없음"으로 안내한다.
 */
export function NotesView({ documentId }: { documentId: string }) {
  const [load, setLoad] = useState<Load>({ phase: "loading" });
  const annotations = useAnnotations(documentId);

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

  if (load.phase === "loading") {
    return (
      <p role="status" className="text-sm text-muted-foreground">
        메모를 불러오는 중입니다…
      </p>
    );
  }
  if (load.phase !== "ready") {
    return (
      <div role="alert" className="flex flex-col items-start gap-2">
        <p className="text-sm text-destructive">
          {load.phase === "missing" ? "문서를 찾을 수 없습니다." : "문서를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요."}
        </p>
        <BackLink href="/documents">문서 목록</BackLink>
      </div>
    );
  }

  const { document } = load;
  const { items } = annotations;
  return (
    <section aria-label="문서별 하이라이트·메모" className="flex flex-col gap-4">
      <BackLink href={`/documents/${documentId}`}>문서 읽기</BackLink>
      <header className="flex flex-col gap-1">
        <h1 className="flex items-center gap-2 text-xl font-semibold">
          <NotebookText aria-hidden className="size-5 shrink-0" />
          하이라이트·메모
        </h1>
        <p className="text-sm text-muted-foreground [overflow-wrap:anywhere]">{document.title}</p>
      </header>

      {annotations.phase === "loading" && (
        <p role="status" className="text-sm text-muted-foreground">
          하이라이트와 메모를 불러오는 중입니다…
        </p>
      )}
      {annotations.phase === "error" && (
        <div role="alert" className="flex flex-col items-start gap-2">
          <p className="text-sm text-destructive">하이라이트와 메모를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.</p>
          <Button type="button" variant="outline" className="h-11 px-4" onClick={annotations.reload}>
            다시 시도
          </Button>
        </div>
      )}
      {annotations.phase === "done" && items.length === 0 && (
        <div className="flex flex-col items-start gap-2 rounded-xl border border-dashed p-4 text-sm">
          <p className="font-medium">아직 하이라이트나 메모가 없습니다.</p>
          <p className="text-muted-foreground">독서 화면에서 글을 선택하고 색을 누르면 하이라이트가, 메모 버튼을 누르면 메모가 이곳에 모입니다.</p>
          <Link href={`/documents/${documentId}`} className="inline-flex min-h-11 items-center font-medium underline underline-offset-4">
            문서 읽으러 가기
          </Link>
        </div>
      )}
      {items.length > 0 && (
        <>
          <p aria-live="polite" className="text-sm text-muted-foreground">
            {items.length}개
          </p>
          <ul className="flex flex-col gap-3">
            {items.map((annotation) => (
              <li key={annotation.id}>
                <AnnotationCard annotation={annotation} controller={annotations}>
                  {annotation.segment_id ? (
                    <Link
                      href={`/documents/${documentId}?annotation=${annotation.id}`}
                      className="inline-flex min-h-11 w-fit items-center text-sm font-medium underline underline-offset-4"
                    >
                      원문 위치로 이동
                    </Link>
                  ) : (
                    <p className="flex min-h-11 items-center gap-1.5 text-sm text-muted-foreground">
                      <MapPinOff aria-hidden className="size-4 shrink-0" />
                      원문 위치를 찾을 수 없음
                    </p>
                  )}
                </AnnotationCard>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
