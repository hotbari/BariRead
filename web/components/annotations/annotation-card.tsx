"use client";

import { Pencil, Trash2 } from "lucide-react";
import { useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";

import { ColorPicker } from "@/components/annotations/color-picker";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import type { AnnotationsController } from "@/hooks/use-annotations";
import { describeAnnotationError, type AnnotationRead, type AnnotationUpdate } from "@/lib/api/annotations";
import { COLOR_LABELS, COLOR_SWATCH, colorOf } from "@/lib/annotation-display";
import { cn } from "@/lib/utils";

type Mode = "view" | "edit" | "confirm-delete";

/**
 * 하이라이트·메모 한 건: 색 이름, 선택 원문, 메모를 보여 주고 수정(색·메모)·삭제(확인)를 한다.
 * 저장은 "저장"을 눌렀을 때만 일어나고, 비운 메모는 서버가 메모 없음으로 저장한다. 메모 입력창에서 Ctrl/⌘+Enter로도 저장한다.
 * 독서 화면의 편집 시트와 문서별 메모 목록이 같이 쓴다.
 */
export function AnnotationCard({
  annotation,
  controller,
  initialEditing = false,
  onSaved,
  children,
}: {
  annotation: AnnotationRead;
  controller: Pick<AnnotationsController, "update" | "remove">;
  initialEditing?: boolean;
  /** 수정을 저장한 뒤 */
  onSaved?: () => void;
  /** 선택 원문 아래에 붙이는 내용(원문 위치로 가는 링크 등) */
  children?: ReactNode;
}) {
  const color = colorOf(annotation.color);
  const [mode, setMode] = useState<Mode>(initialEditing ? "edit" : "view");
  const [draftColor, setDraftColor] = useState(color);
  const [draftNote, setDraftNote] = useState(annotation.note ?? "");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function changeMode(next: Mode) {
    setMode(next);
    setError(null);
    setDraftColor(color);
    setDraftNote(annotation.note ?? "");
  }

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const patch: AnnotationUpdate = {};
    if (draftColor !== color) patch.color = draftColor;
    if (draftNote.trim() !== (annotation.note ?? "").trim()) patch.note = draftNote.trim() === "" ? null : draftNote;
    if (Object.keys(patch).length === 0) return changeMode("view");

    setPending(true);
    setError(null);
    try {
      await controller.update(annotation.id, patch);
      setMode("view");
      onSaved?.();
    } catch (failure) {
      setError(describeAnnotationError(failure));
    } finally {
      setPending(false);
    }
  }

  async function handleDelete() {
    setPending(true);
    setError(null);
    try {
      await controller.remove(annotation.id);
    } catch (failure) {
      setError(describeAnnotationError(failure));
      setPending(false);
    }
  }

  function handleNoteKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  return (
    <article
      aria-label={`${COLOR_LABELS[color]} ${annotation.note ? "메모" : "하이라이트"}`}
      className="flex flex-col gap-3 rounded-xl border bg-card p-4 text-card-foreground"
    >
      <p className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
        <span aria-hidden className={cn("size-3 rounded-full border border-foreground/30", COLOR_SWATCH[color])} />
        {COLOR_LABELS[color]} {annotation.note ? "메모" : "하이라이트"}
      </p>
      <blockquote className="border-l-2 pl-3 text-sm [overflow-wrap:anywhere]">
        {annotation.selected_text ?? "선택한 글이 기록되어 있지 않습니다."}
      </blockquote>
      {children}

      {mode === "edit" ? (
        <form onSubmit={handleSave} className="flex flex-col gap-3">
          <ColorPicker value={draftColor} onChange={setDraftColor} disabled={pending} />
          <div className="flex flex-col gap-1.5">
            <Label htmlFor={`note-${annotation.id}`}>메모</Label>
            <Textarea
              id={`note-${annotation.id}`}
              value={draftNote}
              onChange={(event) => setDraftNote(event.target.value)}
              onKeyDown={handleNoteKeyDown}
              disabled={pending}
              placeholder="이 부분에 대한 생각을 적어 두세요. 비워 두면 메모 없는 하이라이트가 됩니다."
              autoFocus={initialEditing}
            />
          </div>
          <div className="flex gap-2">
            <Button type="submit" disabled={pending} className="h-11 flex-1 px-4 sm:flex-none">
              {pending ? "저장하는 중…" : "저장"}
            </Button>
            <Button type="button" variant="outline" disabled={pending} className="h-11 flex-1 px-4 sm:flex-none" onClick={() => changeMode("view")}>
              취소
            </Button>
          </div>
        </form>
      ) : (
        <>
          {annotation.note ? (
            <p className="text-sm whitespace-pre-wrap [overflow-wrap:anywhere]">{annotation.note}</p>
          ) : (
            <p className="text-sm text-muted-foreground">메모가 없습니다.</p>
          )}
          {mode === "confirm-delete" ? (
            <div role="group" aria-label="삭제 확인" className="flex flex-col gap-2 rounded-md border border-destructive/40 p-3 text-sm">
              <p>이 {annotation.note ? "메모와 하이라이트를" : "하이라이트를"} 삭제할까요? 되돌릴 수 없습니다.</p>
              <div className="flex gap-2">
                <Button type="button" variant="destructive" disabled={pending} className="h-11 flex-1 px-4 sm:flex-none" onClick={handleDelete}>
                  {pending ? "삭제하는 중…" : "삭제"}
                </Button>
                <Button type="button" variant="outline" disabled={pending} className="h-11 flex-1 px-4 sm:flex-none" onClick={() => changeMode("view")}>
                  취소
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex gap-2">
              <Button type="button" variant="outline" className="h-11 px-4" onClick={() => changeMode("edit")}>
                <Pencil aria-hidden />
                수정
              </Button>
              <Button type="button" variant="outline" className="h-11 px-4" onClick={() => changeMode("confirm-delete")}>
                <Trash2 aria-hidden />
                삭제
              </Button>
            </div>
          )}
        </>
      )}

      {error && (
        <p role="alert" className="text-sm text-destructive [overflow-wrap:anywhere]">
          {error}
        </p>
      )}
    </article>
  );
}
