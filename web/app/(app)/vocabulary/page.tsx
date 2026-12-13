import { VocabularyView } from "@/components/vocabulary/vocabulary-view";

export default function VocabularyPage() {
  return (
    <div className="max-w-3xl">
      <h1 className="text-2xl font-semibold">단어장</h1>
      <VocabularyView />
    </div>
  );
}
