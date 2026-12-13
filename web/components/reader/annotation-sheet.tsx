"use client";

import { X } from "lucide-react";
import { useEffect, useState, type FormEvent, type KeyboardEvent } from "react";

import { AnnotationCard } from "@/components/annotations/annotation-card";
import { ColorPicker } from "@/components/annotations/color-picker";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import type { ReaderNotes } from "@/hooks/use-reader-notes";
import { describeAnnotationError, type AnnotationColor } from "@/lib/api/annotations";
import type { SegmentSelection } from "@/lib/selection";
import { cn } from "@/lib/utils";

/** 선택한 글에 색과 메모를 정해 저장한다. 저장은 "저장"을 눌렀을 때만 일어나고, 성공하면 시트를 닫는다. */
function DraftForm({ selection, notes }: { selection: SegmentSelection; notes: ReaderNotes }) {
  const [color, setColor] = useState<AnnotationColor>("YELLOW");
  const [note, setNote] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setError(null);
    try {
      await notes.annotations.create(selection, { color, note: note.trim() === "" ? null : note });
      window.getSelection()?.removeAllRanges();
      notes.closeEditor();
    } catch (failure) {
      setError(describeAnnotationError(failure));
      setPending(false);
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-3">
      <p className="line-clamp-3 border-l-2 pl-3 text-sm text-muted-foreground [overflow-wrap:anywhere]">{selection.text}</p>
      <ColorPicker value={color} onChange={setColor} disabled={pending} />
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="draft-note">메모</Label>
        <Textarea
          id="draft-note"
          value={note}
          onChange={(event) => setNote(event.target.value)}
          onKeyDown={handleKeyDown}
          disabled={pending}
          placeholder="이 부분에 대한 생각을 적어 두세요. Ctrl/⌘+Enter로 저장합니다."
          autoFocus
        />
      </div>
      {error && (
        <p role="alert" className="text-sm text-destructive [overflow-wrap:anywhere]">
          {error}
        </p>
      )}
      <div className="flex gap-2">
        <Button type="submit" disabled={pending} className="h-11 flex-1 px-4 sm:flex-none">
          {pending ? "저장하는 중…" : "저장"}
        </Button>
        <Button type="button" variant="outline" disabled={pending} className="h-11 flex-1 px-4 sm:flex-none" onClick={notes.closeEditor}>
          취소
        </Button>
      </div>
    </form>
  );
}

/**
 * 독서 화면의 하이라이트·메모 시트. 선택에 새 메모를 쓰거나(draft), 본문에서 칠한 부분을 눌러 연 주석의 색·메모를 고치고 지운다(edit).
 * 분석 패널과 같은 자리(PC 우측 열, 모바일 하단 시트)에 뜨고, 열려 있을 때는 분석 패널을 닫아 둘이 겹치지 않는다.
 */
export function AnnotationSheet({ notes }: { notes: ReaderNotes }) {
  const { editor, closeEditor, annotations } = notes;
  const open = editor !== null;

  useEffect(() => {
    if (!open) return;
    // 메모를 쓰다 Esc로 글을 잃지 않도록 입력창에 있을 때는 닫지 않는다.
    const handleKey = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape" && !(event.target instanceof HTMLTextAreaElement)) closeEditor();
    };
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [open, closeEditor]);

  if (!editor) return null;
  const items = editor.mode === "edit" ? annotations.items.filter((item) => editor.ids.includes(item.id)) : [];
  return (
    <aside
      aria-label="하이라이트·메모"
      className={cn(
        "flex flex-col gap-3 border bg-background p-4",
        "fixed inset-x-0 bottom-[calc(3.5rem+env(safe-area-inset-bottom))] z-20 max-h-[60dvh] overflow-y-auto overscroll-contain rounded-t-xl border-b-0 shadow-lg",
        "lg:sticky lg:inset-x-auto lg:top-10 lg:bottom-auto lg:z-auto lg:max-h-[calc(100dvh-5rem)] lg:self-start lg:rounded-xl lg:border-b lg:shadow-none",
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <h2 className="min-h-11 content-center text-base font-semibold">
          {editor.mode === "draft" ? "메모 쓰기" : items.length > 1 ? `겹친 하이라이트 ${items.length}개` : "하이라이트·메모"}
        </h2>
        <Button type="button" variant="ghost" aria-label="하이라이트·메모 닫기" className="size-11 shrink-0" onClick={closeEditor}>
          <X aria-hidden className="size-5" />
        </Button>
      </div>
      {editor.mode === "draft" ? (
        <DraftForm selection={editor.selection} notes={notes} />
      ) : (
        items.map((annotation) => (
          <AnnotationCard
            key={annotation.id}
            annotation={annotation}
            controller={annotations}
            initialEditing={items.length === 1}
            onSaved={closeEditor}
          />
        ))
      )}
    </aside>
  );
}
