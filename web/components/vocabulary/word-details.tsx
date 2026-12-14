import { Pencil, Trash2, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useState, type FormEvent, type KeyboardEvent, type ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { describeVocabularyError, type VocabularyContext, type VocabularyDetail } from "@/lib/api/vocabulary";
import { formatDate } from "@/lib/document-display";

/** 길고 붙은 영어 단어·문장이 카드 폭을 밀어내지 않게 한다 */
const WRAP = "[overflow-wrap:anywhere]";

export function DetailSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-1.5">
      <h3 className="text-xs font-semibold text-muted-foreground">{title}</h3>
      <div className={`flex flex-col gap-1.5 text-sm ${WRAP}`}>{children}</div>
    </section>
  );
}

export function ExampleSection({ word }: { word: Pick<VocabularyDetail, "example_sentences"> }) {
  const groups = [
    { title: "일반 예문", examples: word.example_sentences.filter((e) => e.category === "general") },
    { title: "학술 예문", examples: word.example_sentences.filter((e) => e.category === "academic") },
  ];
  return (
    <>
      {groups
        .filter((g) => g.examples.length > 0)
        .map((g) => (
          <DetailSection key={g.title} title={g.title}>
            <ul className="flex flex-col gap-2">
              {g.examples.map((e) => (
                <li key={e.sentence}>
                  <p>{e.sentence}</p>
                  <p className="text-muted-foreground">{e.translation}</p>
                </li>
              ))}
            </ul>
          </DetailSection>
        ))}
    </>
  );
}

/** 문맥 한 건. `onDelete`가 있으면 삭제 버튼과 확인 문구를 보인다(마지막 문맥이어도 단어는 남는다는 점을 안내). */
function ContextItem({
  context,
  documentTitles,
  isLast,
  onDelete,
}: {
  context: VocabularyContext;
  documentTitles: Record<string, string>;
  isLast: boolean;
  onDelete?: (context: VocabularyContext) => Promise<void>;
}) {
  const [confirming, setConfirming] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleDelete() {
    if (!onDelete) return;
    setPending(true);
    setError(null);
    try {
      await onDelete(context);
    } catch (failure) {
      setError(describeVocabularyError(failure));
      setPending(false);
    }
  }

  return (
    <li className="flex flex-col gap-1 rounded-md border px-3 py-2">
      <p lang="en">{context.original_sentence}</p>
      {context.contextual_meaning && <p className="text-muted-foreground">{context.contextual_meaning}</p>}
      <p className="flex flex-wrap items-center gap-x-1 text-xs text-muted-foreground">
        <Link href={`/documents/${context.document_id}`} className="inline-flex min-h-11 items-center font-medium underline underline-offset-4">
          {documentTitles[context.document_id] ?? "원문 문서"}
        </Link>
        <span>· {formatDate(context.created_at)} 저장</span>
      </p>
      {onDelete &&
        (confirming ? (
          <div role="group" aria-label="문맥 삭제 확인" className="flex flex-col gap-2 rounded-md border border-destructive/40 p-3">
            <p>
              이 문맥을 삭제할까요? 단어와 설명, 복습 기록은 그대로 남습니다.
              {isLast && " 마지막 문맥이어도 단어는 단어장에 남습니다."}
            </p>
            {error && <p role="alert">{error}</p>}
            <div className="flex flex-wrap gap-2">
              <Button type="button" variant="destructive" className="h-11 px-4" disabled={pending} onClick={handleDelete}>
                {pending ? "삭제하는 중…" : "문맥 삭제"}
              </Button>
              <Button type="button" variant="outline" className="h-11 px-4" disabled={pending} onClick={() => setConfirming(false)}>
                취소
              </Button>
            </div>
          </div>
        ) : (
          <Button type="button" variant="outline" className="h-11 w-fit gap-2 px-4" onClick={() => setConfirming(true)}>
            <Trash2 aria-hidden />
            문맥 삭제
          </Button>
        ))}
    </li>
  );
}

/**
 * 저장된 문맥: 원문 문장·그 문맥에서의 의미·출처 문서(제목을 알면 제목, 모르면 "문서")로 가는 링크.
 * `onDelete`를 주면(단어 상세) 문맥마다 삭제할 수 있고, 문맥이 하나도 없어도 단어가 남아 있다는 안내를 보인다.
 */
export function ContextSection({
  contexts,
  documentTitles,
  onDelete,
}: {
  contexts: VocabularyContext[];
  documentTitles: Record<string, string>;
  onDelete?: (context: VocabularyContext) => Promise<void>;
}) {
  if (contexts.length === 0) {
    return onDelete ? (
      <DetailSection title="저장된 문맥 (0)">
        <p className="text-muted-foreground">저장된 문맥이 없습니다. 단어와 설명은 그대로 남아 있고, 같은 단어를 다시 저장하면 문맥이 쌓입니다.</p>
      </DetailSection>
    ) : null;
  }
  return (
    <DetailSection title={`저장된 문맥 (${contexts.length})`}>
      <ul className="flex flex-col gap-3">
        {contexts.map((c) => (
          <ContextItem key={c.id} context={c} documentTitles={documentTitles} isLast={contexts.length === 1} onDelete={onDelete} />
        ))}
      </ul>
    </DetailSection>
  );
}

/**
 * 단어 메모: 보기와 수정. 저장은 "저장"을 눌렀을 때만 하고(Ctrl/⌘+Enter도 같다) 비워서 저장하면 메모를 지운다.
 * 저장하면 서버가 돌려준 단어 상세로 `onSave`가 화면을 갱신한다.
 */
export function WordNote({
  note,
  onSave,
}: {
  note: string | null;
  onSave: (note: string | null) => Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(note ?? "");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function startEditing() {
    setDraft(note ?? "");
    setError(null);
    setEditing(true);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPending(true);
    setError(null);
    try {
      await onSave(draft.trim() === "" ? null : draft);
      setEditing(false);
    } catch (failure) {
      setError(describeVocabularyError(failure));
    } finally {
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
    <DetailSection title="메모">
      {editing ? (
        <form onSubmit={handleSubmit} className="flex flex-col gap-2">
          <Label htmlFor="word-note" className="sr-only">
            단어 메모
          </Label>
          <Textarea
            id="word-note"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={handleKeyDown}
            disabled={pending}
            placeholder="이 단어를 기억할 나만의 메모. 비워서 저장하면 메모가 지워집니다."
            autoFocus
          />
          {error && <p role="alert" className="text-destructive">{error}</p>}
          <div className="flex gap-2">
            <Button type="submit" className="h-11 px-4" disabled={pending}>
              {pending ? "저장하는 중…" : "저장"}
            </Button>
            <Button type="button" variant="outline" className="h-11 px-4" disabled={pending} onClick={() => setEditing(false)}>
              취소
            </Button>
          </div>
        </form>
      ) : (
        <>
          {note ? <p className="whitespace-pre-wrap">{note}</p> : <p className="text-muted-foreground">메모가 없습니다.</p>}
          <Button type="button" variant="outline" className="h-11 w-fit gap-2 px-4" onClick={startEditing}>
            <Pencil aria-hidden />
            {note ? "메모 수정" : "메모 쓰기"}
          </Button>
        </>
      )}
    </DetailSection>
  );
}

/**
 * PRD 2.5의 저장 항목 중 단어·문맥 밖의 설명 전체: 사전적 의미, 어원(불확실 표시), 관련 단어, 예문, 메모.
 * `note`를 주면 메모 구역을 그것으로 바꾼다(단어 상세는 수정할 수 있는 `WordNote`를 넣는다).
 */
export function WordExplanation({ word, note }: { word: VocabularyDetail; note?: ReactNode }) {
  return (
    <>
      <DetailSection title="사전적 의미">
        {word.dictionary_definition ? <p>{word.dictionary_definition}</p> : <p className="text-muted-foreground">저장된 정의가 없습니다.</p>}
      </DetailSection>
      <DetailSection title="어원">
        {word.etymology_uncertain && (
          <p role="note" className="flex items-start gap-2 rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-destructive">
            <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
            <span>
              <Badge variant="destructive" className="mr-1.5">
                불확실
              </Badge>
              AI가 어원을 확신하지 못했습니다. 사실로 받아들이지 말고 어원 사전으로 확인해 주세요.
            </span>
          </p>
        )}
        {word.etymology ? <p>{word.etymology}</p> : <p className="text-muted-foreground">확실한 어원 정보가 없습니다.</p>}
      </DetailSection>
      {word.related_words.length > 0 && (
        <DetailSection title="관련 단어">
          <ul className="flex flex-col gap-1">
            {word.related_words.map((w) => (
              <li key={`${w.word}-${w.relation}`}>
                <span className="font-medium">{w.word}</span> · {w.relation}
              </li>
            ))}
          </ul>
        </DetailSection>
      )}
      <ExampleSection word={word} />
      {note ?? (
        <DetailSection title="메모">
          {word.note ? <p className="whitespace-pre-wrap">{word.note}</p> : <p className="text-muted-foreground">메모가 없습니다.</p>}
        </DetailSection>
      )}
    </>
  );
}
