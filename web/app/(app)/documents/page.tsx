import { DocumentsView } from "@/components/documents/documents-view";

export default function DocumentsPage() {
  return (
    <div className="max-w-3xl">
      <h1 className="text-2xl font-semibold">문서</h1>
      <DocumentsView />
    </div>
  );
}
