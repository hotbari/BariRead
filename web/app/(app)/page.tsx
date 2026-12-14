import { StatsSummaryCard } from "@/components/home/stats-summary-card";
import { TodayReviewCard } from "@/components/home/today-review-card";

export default function HomePage() {
  return (
    <div className="max-w-3xl">
      <h1 className="text-2xl font-semibold">홈</h1>
      <div className="mt-6 flex flex-col gap-4">
        <section className="rounded-xl border bg-card p-5 text-card-foreground">
          <h2 className="text-base font-semibold">최근 읽은 문서</h2>
          <p className="mt-2 text-sm text-muted-foreground">아직 읽은 문서가 없습니다.</p>
        </section>
        <TodayReviewCard />
        <StatsSummaryCard />
      </div>
    </div>
  );
}
