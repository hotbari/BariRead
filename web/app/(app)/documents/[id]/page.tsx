import { Suspense } from "react";

import { ReaderView } from "@/components/reader/reader-view";

async function Reader({ params }: PageProps<"/documents/[id]">) {
  const { id } = await params;
  return <ReaderView key={id} documentId={id} />;
}

export default function DocumentReaderPage(props: PageProps<"/documents/[id]">) {
  return (
    <Suspense fallback={<p role="status" className="text-sm text-muted-foreground">문서를 불러오는 중입니다…</p>}>
      <Reader {...props} />
    </Suspense>
  );
}
