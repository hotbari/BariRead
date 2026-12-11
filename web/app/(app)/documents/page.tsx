import { FileText } from "lucide-react";

export default function DocumentsPage() {
  return (
    <>
      <h1 className="text-2xl font-semibold">문서</h1>
      <div className="mt-6 flex flex-col items-center gap-3 rounded-xl border border-dashed px-6 py-16 text-center">
        <FileText aria-hidden className="size-8 text-muted-foreground" />
        <h2 className="text-base font-semibold">등록한 문서가 없습니다</h2>
        <p className="text-sm text-muted-foreground">
          문서 등록은 준비 중입니다. 등록한 문서는 이곳에 목록으로 표시됩니다.
        </p>
      </div>
    </>
  );
}
