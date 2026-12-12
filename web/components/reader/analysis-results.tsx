import { TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import type { AnalysisContext, SentenceAnalysis, WordAnalysis } from "@/lib/api/ai";
import type { TranslationResult } from "@/lib/api/translations";

/** 길고 붙은 영어 단어·한국어 번역이 패널 폭을 밀어내지 않게 한다 */
const WRAP = "[overflow-wrap:anywhere]";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-1.5">
      <h3 className="text-xs font-semibold text-muted-foreground">{title}</h3>
      <div className={`flex flex-col gap-1.5 text-sm ${WRAP}`}>{children}</div>
    </section>
  );
}

/** PRD 12장 원칙 6: AI가 만든 설명과 검증된 사전 정보를 구분한다. */
export function AiNotice() {
  return (
    <p className="rounded-md bg-muted px-3 py-2 text-xs text-muted-foreground">
      AI가 생성한 설명입니다. 검증된 사전 정보가 아니므로 중요한 내용은 사전·원문으로 확인해 주세요.
    </p>
  );
}

function ContextDetails({ context }: { context: AnalysisContext }) {
  return (
    <details className="text-xs text-muted-foreground">
      <summary className="flex min-h-11 cursor-pointer items-center">분석에 사용한 문맥</summary>
      <div className={`flex flex-col gap-1.5 pb-2 ${WRAP}`}>
        {context.previous_sentence && <p>앞 문장: {context.previous_sentence}</p>}
        <p>선택한 문장: {context.sentence}</p>
        {context.next_sentence && <p>뒤 문장: {context.next_sentence}</p>}
      </div>
    </details>
  );
}

function Quote({ label, text }: { label: string; text: string }) {
  return (
    <div className="flex flex-col gap-1 rounded-md border px-3 py-2">
      <span className="text-xs font-semibold text-muted-foreground">{label}</span>
      <p className={`text-sm whitespace-pre-wrap ${WRAP}`}>{text}</p>
    </div>
  );
}

export function WordAnalysisView({ data }: { data: WordAnalysis }) {
  const general = data.example_sentences.filter((e) => e.category === "general");
  const academic = data.example_sentences.filter((e) => e.category === "academic");
  return (
    <div className="flex flex-col gap-4">
      <AiNotice />
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <p className={`text-lg font-semibold ${WRAP}`}>{data.lemma}</p>
        <Badge variant="outline">{data.part_of_speech}</Badge>
      </div>
      <Section title="문맥상 의미">
        <p>{data.contextual_meaning}</p>
      </Section>
      <Section title="영어 정의">
        <p>{data.dictionary_definition}</p>
      </Section>
      <Section title="어원">
        {data.etymology_uncertain && (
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
        {data.etymology ? <p>{data.etymology}</p> : <p className="text-muted-foreground">확실한 어원 정보가 없습니다.</p>}
      </Section>
      {data.related_words.length > 0 && (
        <Section title="관련 단어">
          <ul className="flex flex-col gap-1">
            {data.related_words.map((w) => (
              <li key={`${w.word}-${w.relation}`}>
                <span className="font-medium">{w.word}</span> · {w.relation}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {general.length > 0 && <ExampleList title="일반 예문" examples={general} />}
      {academic.length > 0 && <ExampleList title="학술 예문" examples={academic} />}
      {data.similar_words.length > 0 && (
        <Section title="유사 단어">
          <ul className="flex flex-col gap-1">
            {data.similar_words.map((w) => (
              <li key={w.word}>
                <span className="font-medium">{w.word}</span> · {w.difference}
              </li>
            ))}
          </ul>
        </Section>
      )}
      <ContextDetails context={data.context} />
    </div>
  );
}

function ExampleList({ title, examples }: { title: string; examples: WordAnalysis["example_sentences"] }) {
  return (
    <Section title={title}>
      <ul className="flex flex-col gap-2">
        {examples.map((e) => (
          <li key={e.sentence}>
            <p>{e.sentence}</p>
            <p className="text-muted-foreground">{e.translation}</p>
          </li>
        ))}
      </ul>
    </Section>
  );
}

export function SentenceAnalysisView({ data }: { data: SentenceAnalysis }) {
  return (
    <div className="flex flex-col gap-4">
      <AiNotice />
      <Quote label="원문" text={data.selected_text} />
      <Quote label="번역" text={data.translation} />
      <Section title="문장 구조">
        <p>{data.structure}</p>
      </Section>
      {data.key_grammar.length > 0 && (
        <Section title="핵심 문법">
          <ul className="flex flex-col gap-1.5">
            {data.key_grammar.map((g) => (
              <li key={g.point}>
                <span className="font-medium">{g.point}</span> · {g.explanation}
              </li>
            ))}
          </ul>
        </Section>
      )}
      {data.key_vocabulary.length > 0 && (
        <Section title="핵심 어휘">
          <ul className="flex flex-col gap-1.5">
            {data.key_vocabulary.map((v) => (
              <li key={v.term}>
                <span className="font-medium">{v.term}</span> · {v.meaning}
              </li>
            ))}
          </ul>
        </Section>
      )}
      <Section title="문맥상 의미">
        <p>{data.contextual_meaning}</p>
      </Section>
      {data.similar_expressions.length > 0 && (
        <Section title="유사 표현">
          <ul className="flex flex-col gap-1.5">
            {data.similar_expressions.map((e) => (
              <li key={e.expression}>
                <span className="font-medium">{e.expression}</span> · {e.explanation}
              </li>
            ))}
          </ul>
        </Section>
      )}
      <ContextDetails context={data.context} />
    </div>
  );
}

export function TranslationView({ data }: { data: TranslationResult }) {
  return (
    <div className="flex flex-col gap-4">
      <p className="rounded-md bg-muted px-3 py-2 text-xs text-muted-foreground">
        AI가 번역한 결과입니다. 원문과 다를 수 있으니 중요한 내용은 원문으로 확인해 주세요.
      </p>
      <Quote label="원문" text={data.source_text} />
      <Quote label="번역" text={data.translated_text} />
      {data.terms.length > 0 && (
        <Section title="전문 용어">
          <ul className="flex flex-col gap-1.5">
            {data.terms.map((t) => (
              <li key={t.term}>
                <span className="font-medium">{t.term}</span> → {t.translation} · {t.explanation}
              </li>
            ))}
          </ul>
        </Section>
      )}
    </div>
  );
}
