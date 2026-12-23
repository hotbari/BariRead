"use client";

import { FileUp } from "lucide-react";
import { useRef, useState, type ChangeEvent } from "react";

import { Button } from "@/components/ui/button";
import { createPdfDocument, type DocumentRead } from "@/lib/api/documents";
import { describeCreateError } from "@/lib/document-display";

/** 웹 주소로 가져오지 못한 글을 브라우저에서 PDF로 저장해 올리도록 안내하고, 그 자리에서 PDF를 올린다. */
export function PdfFallbackGuide({ onCreated }: { onCreated: (document: DocumentRead) => void }) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setPending(true);
    setError(null);
    try {
      onCreated(await createPdfDocument(file));
    } catch (e) {
      setError(describeCreateError(e).message);
    } finally {
      setPending(false);
    }
  }

  return (
    <section aria-label="PDF로 저장해 읽기" className="flex flex-col gap-3 rounded-lg bg-muted p-3 text-left text-sm">
      <p className="font-medium">브라우저에서 PDF로 저장해 올리면 읽을 수 있습니다.</p>
      <details>
        <summary className="flex min-h-11 cursor-pointer items-center text-muted-foreground">저장 방법 보기</summary>
        <ol className="list-decimal space-y-1 pl-5 text-muted-foreground">
          <li>브라우저에서 글을 열고(로그인이 필요하면 로그인한 채로) 끝까지 스크롤합니다.</li>
          <li>인쇄를 엽니다(Mac: Cmd+P, Windows: Ctrl+P).</li>
          <li>대상을 &quot;PDF로 저장&quot;으로 바꾸고 저장합니다.</li>
          <li>아래 &quot;PDF 올리기&quot;로 저장한 파일을 고릅니다.</li>
        </ol>
      </details>
      <input ref={inputRef} type="file" accept="application/pdf,.pdf" hidden onChange={handleFile} />
      <Button type="button" variant="outline" disabled={pending} onClick={() => inputRef.current?.click()} className="h-11 w-fit px-4">
        <FileUp aria-hidden />
        {pending ? "올리는 중…" : "PDF 올리기"}
      </Button>
      {error && (
        <p role="alert" className="text-destructive">
          {error}
        </p>
      )}
    </section>
  );
}
