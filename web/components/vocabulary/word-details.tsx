import { TriangleAlert } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import type { VocabularyContext, VocabularyDetail } from "@/lib/api/vocabulary";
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

/** 저장된 문맥: 원문 문장·그 문맥에서의 의미·출처 문서(제목을 알면 제목, 모르면 "문서")로 가는 링크 */
export function ContextSection({
  contexts,
  documentTitles,
}: {
  contexts: VocabularyContext[];
  documentTitles: Record<string, string>;
}) {
  if (contexts.length === 0) return null;
  return (
    <DetailSection title={`저장된 문맥 (${contexts.length})`}>
      <ul className="flex flex-col gap-3">
        {contexts.map((c) => (
          <li key={c.id} className="flex flex-col gap-1 rounded-md border px-3 py-2">
            <p lang="en">{c.original_sentence}</p>
            {c.contextual_meaning && <p className="text-muted-foreground">{c.contextual_meaning}</p>}
            <p className="flex flex-wrap items-center gap-x-1 text-xs text-muted-foreground">
              <Link href={`/documents/${c.document_id}`} className="inline-flex min-h-11 items-center font-medium underline underline-offset-4">
                {documentTitles[c.document_id] ?? "원문 문서"}
              </Link>
              <span>· {formatDate(c.created_at)} 저장</span>
            </p>
          </li>
        ))}
      </ul>
    </DetailSection>
  );
}

/** PRD 2.5의 저장 항목 중 단어·문맥 밖의 설명 전체: 사전적 의미, 어원(불확실 표시), 관련 단어, 예문, 메모 */
export function WordExplanation({ word }: { word: VocabularyDetail }) {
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
      <DetailSection title="메모">
        {word.note ? <p className="whitespace-pre-wrap">{word.note}</p> : <p className="text-muted-foreground">메모가 없습니다.</p>}
      </DetailSection>
    </>
  );
}
