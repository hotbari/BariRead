import { StatsView } from "@/components/stats/stats-view";

export default function StatsPage() {
  return (
    <div className="max-w-3xl">
      <h1 className="text-2xl font-semibold">학습 통계</h1>
      <StatsView />
    </div>
  );
}
