import { RecentDocumentsCard } from "@/components/home/recent-documents-card";
import { StatsSummaryCard } from "@/components/home/stats-summary-card";
import { TodayReviewCard } from "@/components/home/today-review-card";

export default function HomePage() {
  return (
    <div className="max-w-3xl">
      <h1 className="text-2xl font-semibold">홈</h1>
      <div className="mt-6 flex flex-col gap-4">
        <RecentDocumentsCard />
        <TodayReviewCard />
        <StatsSummaryCard />
      </div>
    </div>
  );
}
