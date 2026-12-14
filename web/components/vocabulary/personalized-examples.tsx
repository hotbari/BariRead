"use client";

import { Sparkles } from "lucide-react";

import { ErrorView } from "@/components/reader/analysis-panel";
import { Button } from "@/components/ui/button";
import { usePersonalizedExamples } from "@/hooks/use-personalized-examples";
import type { PersonalizedExamples } from "@/lib/api/ai";

/** 길고 붙은 영어 문장·번역이 카드 폭을 밀어내지 않게 한다 */
const WRAP = "[overflow-wrap:anywhere]";

function contextsNote(used: number): string {
  return used > 0 ? `저장한 문맥 ${used}개를 참고했습니다.` : "저장한 문맥이 없어 단어만으로 만들었습니다.";
}

/** 예문과 번역은 서버가 준 글이므로 항상 텍스트로만 렌더링한다. */
function Result({ result }: { result: PersonalizedExamples }) {
  return (
    <div className="flex flex-col gap-3">
      {result.ai_generated && (
        <p className="rounded-md bg-muted px-3 py-2 text-xs text-muted-foreground">
          <strong className="font-semibold text-foreground">AI가 생성한 예문</strong>입니다. 검증된 사전 예문이 아니므로 중요한 내용은 사전·원문으로 확인해 주세요.
        </p>
      )}
      <p className="text-xs text-muted-foreground">{contextsNote(result.contexts_used)}</p>
      {result.examples.length === 0 ? (
        <p className="text-sm text-muted-foreground">만들어진 예문이 없습니다.</p>
      ) : (
        <ul aria-label="AI가 생성한 예문 목록" className="flex flex-col gap-2">
          {result.examples.map((example, index) => (
            <li key={index} className={`flex flex-col gap-1 rounded-md border px-3 py-2 text-sm ${WRAP}`}>
              <p lang="en">{example.sentence}</p>
              <p className="text-muted-foreground">{example.translation}</p>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/**
 * 단어 상세의 "내 단어로 예문 만들기". 버튼을 눌러야만 AI를 호출한다(PRD 12장 원칙 9).
 * 호출할 때마다 AI 사용 한도를 쓰므로 단어를 열었다는 이유만으로는 요청하지 않는다.
 */
export function PersonalizedExamplesSection({ vocabularyId }: { vocabularyId: string }) {
  const { state, run } = usePersonalizedExamples(vocabularyId);
  const loading = state.phase === "loading";

  return (
    <section aria-labelledby="personalized-examples-heading" className="flex flex-col gap-3">
      <h2 id="personalized-examples-heading" className="text-sm font-semibold">
        내 단어로 만든 예문
      </h2>
      <p className="text-xs text-muted-foreground">저장한 단어와 문맥을 참고해 AI가 새 예문을 만듭니다. 누를 때마다 AI 사용 한도를 씁니다.</p>
      <Button type="button" variant="outline" className="h-11 w-fit gap-2 px-4" disabled={loading} onClick={run}>
        <Sparkles aria-hidden />
        {loading ? "예문을 만드는 중…" : "내 단어로 예문 만들기"}
      </Button>
      <div aria-live="polite">
        {loading && (
          <p role="status" className="text-sm text-muted-foreground">
            예문을 만드는 중입니다…
          </p>
        )}
        {state.phase === "error" && <ErrorView error={state.error} onRetry={run} />}
        {state.phase === "success" && <Result result={state.result} />}
      </div>
    </section>
  );
}
