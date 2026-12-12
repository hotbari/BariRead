import { Suspense } from "react";

import { VocabularyDetailView } from "@/components/vocabulary/vocabulary-detail-view";

async function Detail({ params }: PageProps<"/vocabulary/[id]">) {
  const { id } = await params;
  return <VocabularyDetailView key={id} vocabularyId={id} />;
}

export default function VocabularyDetailPage(props: PageProps<"/vocabulary/[id]">) {
  return (
    <div className="max-w-3xl">
      <Suspense fallback={<p role="status" className="text-sm text-muted-foreground">단어를 불러오는 중입니다…</p>}>
        <Detail {...props} />
      </Suspense>
    </div>
  );
}
