"use client";

import Link from "next/link";
import { useRef, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { createPdfDocument, createWebDocument, type DocumentRead } from "@/lib/api/documents";
import { describeCreateError, type CreateErrorInfo } from "@/lib/document-display";
import { cn } from "@/lib/utils";

type Mode = "pdf" | "web";

const MODES: { value: Mode; label: string }[] = [
  { value: "pdf", label: "PDF 파일" },
  { value: "web", label: "웹 주소" },
];

export function DocumentCreateForm({ onCreated }: { onCreated: (document: DocumentRead) => void }) {
  const formRef = useRef<HTMLFormElement>(null);
  const [mode, setMode] = useState<Mode>("pdf");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<CreateErrorInfo | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  function switchMode(next: Mode) {
    setMode(next);
    setError(null);
    setNotice(null);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const title = String(data.get("title") ?? "").trim() || undefined;
    const author = String(data.get("author") ?? "").trim() || undefined;

    const fileInput = event.currentTarget.elements.namedItem("file") as HTMLInputElement | null;
    const file = fileInput?.files?.[0];
    if (mode === "pdf" && !file) {
      setNotice(null);
      setError({ message: "등록할 PDF 파일을 선택해 주세요." });
      return;
    }

    setPending(true);
    setError(null);
    setNotice(null);
    try {
      const created =
        mode === "pdf"
          ? await createPdfDocument(file!, { title, author })
          : await createWebDocument(String(data.get("url") ?? "").trim(), { title, author });
      formRef.current?.reset();
      setNotice(`"${created.title}" 문서를 등록했습니다.`);
      onCreated(created);
    } catch (e) {
      setError(describeCreateError(e));
    } finally {
      setPending(false);
    }
  }

  return (
    <section aria-labelledby="create-heading" className="rounded-xl border bg-card p-4 text-card-foreground md:p-5">
      <h2 id="create-heading" className="text-base font-semibold">
        문서 등록
      </h2>
      <div role="group" aria-label="등록 방식" className="mt-3 flex gap-2">
        {MODES.map(({ value, label }) => (
          <Button
            key={value}
            type="button"
            variant={mode === value ? "default" : "outline"}
            aria-pressed={mode === value}
            onClick={() => switchMode(value)}
            className="h-11 flex-1 sm:flex-none sm:px-6"
          >
            {label}
          </Button>
        ))}
      </div>

      <form ref={formRef} onSubmit={handleSubmit} className="mt-4 flex flex-col gap-4">
        {mode === "pdf" ? (
          <div className="flex flex-col gap-2">
            <Label htmlFor="doc-file">PDF 파일</Label>
            <Input
              key="file"
              id="doc-file"
              name="file"
              type="file"
              accept="application/pdf,.pdf"
              className="h-11 py-2"
            />
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            <Label htmlFor="doc-url">웹 아티클 주소</Label>
            <Input
              key="url"
              id="doc-url"
              name="url"
              type="url"
              inputMode="url"
              placeholder="https://example.com/article"
              required
              className="h-11"
            />
          </div>
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="flex flex-col gap-2">
            <Label htmlFor="doc-title">제목 (선택)</Label>
            <Input id="doc-title" name="title" maxLength={500} className="h-11" />
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="doc-author">작성자 (선택)</Label>
            <Input id="doc-author" name="author" maxLength={500} className="h-11" />
          </div>
        </div>

        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error.message}
            {error.duplicateOf && (
              <>
                {" "}
                <Link
                  href={`/documents/${error.duplicateOf}`}
                  className="inline-flex min-h-11 items-center font-medium underline underline-offset-4"
                >
                  기존 문서 열기
                </Link>
              </>
            )}
          </p>
        )}
        {notice && (
          <p role="status" className={cn("text-sm text-foreground")}>
            {notice}
          </p>
        )}

        <Button type="submit" disabled={pending} className="h-11 w-full text-base sm:w-auto sm:self-start sm:px-8">
          {pending ? "등록 중…" : "등록"}
        </Button>
      </form>
    </section>
  );
}
