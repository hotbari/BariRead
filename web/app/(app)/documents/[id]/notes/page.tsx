import { Suspense } from "react";

import { NotesView } from "@/components/notes/notes-view";

async function Notes({ params }: PageProps<"/documents/[id]/notes">) {
  const { id } = await params;
  return <NotesView key={id} documentId={id} />;
}

export default function DocumentNotesPage(props: PageProps<"/documents/[id]/notes">) {
  return (
    <div className="max-w-3xl">
      <Suspense fallback={<p role="status" className="text-sm text-muted-foreground">메모를 불러오는 중입니다…</p>}>
        <Notes {...props} />
      </Suspense>
    </div>
  );
}
