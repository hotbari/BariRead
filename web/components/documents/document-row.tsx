"use client";

import { Pencil, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent } from "react";

import { PdfFallbackGuide } from "@/components/documents/pdf-fallback-guide";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { deleteDocument, updateDocument, type DocumentRead } from "@/lib/api/documents";
import { describeFailure, formatDate, STATUS_LABELS, TYPE_LABELS } from "@/lib/document-display";

type Mode = "view" | "edit" | "confirm-delete";

const ACTION_ERROR = "요청을 처리하지 못했습니다. 잠시 후 다시 시도해 주세요.";

export function DocumentRow({
  document,
  onUpdated,
  onDeleted,
  onCreated,
}: {
  document: DocumentRead;
  onUpdated: (document: DocumentRead) => void;
  onDeleted: (id: string) => void;
  /** 실패한 웹 문서 대신 PDF를 올렸을 때 */
  onCreated: (document: DocumentRead) => void;
}) {
  const [mode, setMode] = useState<Mode>("view");
  const [title, setTitle] = useState(document.title);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const failure = document.status === "FAILED" ? describeFailure(document.failure_code) : null;

  function changeMode(next: Mode) {
    setMode(next);
    setError(null);
    setTitle(document.title);
  }

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next = title.trim();
    if (!next || next === document.title) return changeMode("view");

    setPending(true);
    setError(null);
    try {
      onUpdated(await updateDocument(document.id, { title: next }));
      setMode("view");
    } catch {
      setError(ACTION_ERROR);
    } finally {
      setPending(false);
    }
  }

  async function handleDelete() {
    setPending(true);
    setError(null);
    try {
      await deleteDocument(document.id);
      onDeleted(document.id);
    } catch {
      setError(ACTION_ERROR);
      setPending(false);
    }
  }

  return (
    <li className="flex flex-col gap-3 rounded-xl border bg-card p-4 text-card-foreground">
      {mode === "edit" ? (
        <form onSubmit={handleSave} className="flex flex-col gap-2 sm:flex-row">
          <Input
            aria-label="제목"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            maxLength={500}
            required
            autoFocus
            className="h-11"
          />
          <div className="flex gap-2">
            <Button type="submit" disabled={pending} className="h-11 flex-1 sm:flex-none sm:px-5">
              저장
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={pending}
              onClick={() => changeMode("view")}
              className="h-11 flex-1 sm:flex-none sm:px-5"
            >
              취소
            </Button>
          </div>
        </form>
      ) : (
        <Link
          href={`/documents/${document.id}`}
          className="flex min-h-11 items-center text-base font-semibold break-words underline-offset-4 hover:underline"
        >
          <span className="min-w-0 [overflow-wrap:anywhere]">{document.title}</span>
        </Link>
      )}

      <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        <Badge variant="outline">{TYPE_LABELS[document.document_type] ?? document.document_type}</Badge>
        <Badge variant={document.status === "FAILED" ? "destructive" : "secondary"}>
          {STATUS_LABELS[document.status] ?? document.status}
        </Badge>
        <span>{formatDate(document.created_at)}</span>
        {document.author && <span className="[overflow-wrap:anywhere]">· {document.author}</span>}
      </div>

      {failure && (
        <>
          <p className="text-sm text-destructive">{failure.reason}</p>
          {failure.pdfFallback && <PdfFallbackGuide onCreated={onCreated} />}
        </>
      )}

      {mode === "confirm-delete" ? (
        <div className="flex flex-col gap-2 rounded-lg bg-muted p-3 sm:flex-row sm:items-center">
          <p className="text-sm [overflow-wrap:anywhere] sm:flex-1">
            &quot;{document.title}&quot; 문서를 삭제할까요? 저장한 독서 기록도 함께 삭제되며 되돌릴 수 없습니다.
          </p>
          <div className="flex gap-2">
            <Button
              type="button"
              variant="destructive"
              disabled={pending}
              onClick={handleDelete}
              className="h-11 flex-1 sm:flex-none sm:px-5"
            >
              {pending ? "삭제 중…" : "삭제"}
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={pending}
              onClick={() => changeMode("view")}
              className="h-11 flex-1 sm:flex-none sm:px-5"
            >
              취소
            </Button>
          </div>
        </div>
      ) : mode === "view" ? (
        <div className="flex gap-2">
          <Button type="button" variant="outline" onClick={() => changeMode("edit")} className="h-11 px-4">
            <Pencil aria-hidden />
            제목 수정
          </Button>
          <Button type="button" variant="outline" onClick={() => changeMode("confirm-delete")} className="h-11 px-4">
            <Trash2 aria-hidden />
            삭제
          </Button>
        </div>
      ) : null}

      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
    </li>
  );
}
