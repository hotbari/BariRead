import { Suspense } from "react";

import { ReaderView } from "@/components/reader/reader-view";

async function Reader({ params, searchParams }: PageProps<"/documents/[id]">) {
  const { id } = await params;
  const { annotation } = await searchParams;
  return <ReaderView key={id} documentId={id} focusAnnotationId={typeof annotation === "string" ? annotation : null} />;
}

export default function DocumentReaderPage(props: PageProps<"/documents/[id]">) {
  return (
    <Suspense fallback={<p role="status" className="text-sm text-muted-foreground">문서를 불러오는 중입니다…</p>}>
      <Reader {...props} />
    </Suspense>
  );
}
