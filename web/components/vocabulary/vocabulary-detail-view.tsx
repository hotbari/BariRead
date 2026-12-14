"use client";

import { ArrowLeft, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { AiNotice } from "@/components/reader/analysis-results";
import { PersonalizedExamplesSection } from "@/components/vocabulary/personalized-examples";
import { ContextSection, WordExplanation, WordNote } from "@/components/vocabulary/word-details";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import { useDocumentTitles } from "@/hooks/use-document-titles";
import {
  deleteVocabulary,
  deleteVocabularyContext,
  describeVocabularyError,
  getVocabulary,
  updateVocabularyNote,
  type VocabularyContext,
  type VocabularyDetail,
} from "@/lib/api/vocabulary";
import { formatDate } from "@/lib/document-display";
import { VOCABULARY_STATUS_LABELS } from "@/lib/vocabulary-display";

type Load = { phase: "loading" } | { phase: "error"; message: string } | { phase: "ready"; word: VocabularyDetail };

function BackLink() {
  return (
    <Link href="/vocabulary" className="inline-flex min-h-11 items-center gap-1.5 text-sm font-medium underline-offset-4 hover:underline">
      <ArrowLeft aria-hidden className="size-4" />
      단어장
    </Link>
  );
}

export function VocabularyDetailView({ vocabularyId }: { vocabularyId: string }) {
  const router = useRouter();
  const documentTitles = useDocumentTitles();
  const [load, setLoad] = useState<Load>({ phase: "loading" });
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const read = useCallback(() => {
    setLoad({ phase: "loading" });
    return getVocabulary(vocabularyId).then(
      (word) => setLoad({ phase: "ready", word }),
      (error: unknown) => setLoad({ phase: "error", message: describeVocabularyError(error) }),
    );
  }, [vocabularyId]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- 마운트 시 서버의 단어 상세를 한 번 읽는다
    void read();
  }, [read]);

  async function handleDelete() {
    setDeleting(true);
    setDeleteError(null);
    try {
      await deleteVocabulary(vocabularyId);
      router.push("/vocabulary");
    } catch (error) {
      setDeleteError(describeVocabularyError(error));
      setDeleting(false);
    }
  }

  /** 메모를 저장한다. 서버가 돌려준 단어 상세로 화면을 바꾼다(실패하면 던져 입력을 유지한다). */
  async function handleSaveNote(note: string | null) {
    const word = await updateVocabularyNote(vocabularyId, note);
    setLoad({ phase: "ready", word });
  }

  /** 문맥 하나를 지운다. 마지막 문맥이어도 단어는 남으므로 화면에서 그 문맥만 뺀다. 이미 지워진(404) 문맥도 같게 본다. */
  async function handleDeleteContext(context: VocabularyContext) {
    try {
      await deleteVocabularyContext(vocabularyId, context.id);
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 404)) throw error;
    }
    setLoad((prev) =>
      prev.phase === "ready"
        ? {
            phase: "ready",
            word: {
              ...prev.word,
              contexts: prev.word.contexts.filter((c) => c.id !== context.id),
              context_count: Math.max(prev.word.context_count - 1, 0),
            },
          }
        : prev,
    );
  }

  if (load.phase === "loading") {
    return (
      <p role="status" className="text-sm text-muted-foreground">
        단어를 불러오는 중입니다…
      </p>
    );
  }
  if (load.phase === "error") {
    return (
      <div role="alert" className="flex flex-col items-start gap-3">
        <p className="text-sm text-destructive">{load.message}</p>
        <Button type="button" variant="outline" className="h-11 px-4" onClick={() => void read()}>
          다시 시도
        </Button>
        <BackLink />
      </div>
    );
  }

  const { word } = load;
  return (
    <article aria-label={`${word.term} 상세`} className="flex flex-col gap-5">
      <BackLink />
      <header className="flex flex-col gap-2">
        <h1 className="text-2xl font-semibold [overflow-wrap:anywhere]">{word.term}</h1>
        <div className="flex flex-wrap items-center gap-2">
          {word.lemma.toLowerCase() !== word.term.toLowerCase() && (
            <span className="text-sm text-muted-foreground [overflow-wrap:anywhere]">기본형 {word.lemma}</span>
          )}
          {word.part_of_speech && <Badge variant="outline">{word.part_of_speech}</Badge>}
          <Badge variant="secondary">{VOCABULARY_STATUS_LABELS[word.status]}</Badge>
          <span className="text-sm text-muted-foreground">다음 복습 {formatDate(word.next_review_at)}</span>
        </div>
      </header>
      <AiNotice />
      <WordExplanation word={word} note={<WordNote note={word.note} onSave={handleSaveNote} />} />
      <ContextSection contexts={word.contexts} documentTitles={documentTitles} onDelete={handleDeleteContext} />
      <PersonalizedExamplesSection vocabularyId={word.id} />
      <section aria-label="단어 삭제" className="flex flex-col gap-2 border-t pt-4">
        {!confirming ? (
          <Button type="button" variant="outline" className="h-11 w-fit gap-2 px-4" onClick={() => setConfirming(true)}>
            <Trash2 aria-hidden />
            단어 삭제
          </Button>
        ) : (
          <div role="group" aria-label="삭제 확인" className="flex flex-col gap-2 rounded-md border border-destructive/40 p-3 text-sm">
            <p className="[overflow-wrap:anywhere]">
              &lsquo;{word.term}&rsquo;와 저장된 문맥 {word.context_count}개, 복습 기록이 모두 삭제됩니다. 되돌릴 수 없습니다.
            </p>
            {deleteError && <p role="alert">{deleteError}</p>}
            <div className="flex flex-wrap gap-2">
              <Button type="button" variant="destructive" className="h-11 px-4" disabled={deleting} onClick={handleDelete}>
                {deleting ? "삭제하는 중…" : "삭제"}
              </Button>
              <Button type="button" variant="outline" className="h-11 px-4" disabled={deleting} onClick={() => setConfirming(false)}>
                취소
              </Button>
            </div>
          </div>
        )}
      </section>
    </article>
  );
}
