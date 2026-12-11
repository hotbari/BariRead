const SECTIONS = [
  { title: "최근 읽은 문서", empty: "아직 읽은 문서가 없습니다." },
  { title: "오늘의 복습", empty: "오늘 복습할 단어가 없습니다." },
];

export default function HomePage() {
  return (
    <div className="max-w-3xl">
      <h1 className="text-2xl font-semibold">홈</h1>
      <div className="mt-6 flex flex-col gap-4">
        {SECTIONS.map(({ title, empty }) => (
          <section key={title} className="rounded-xl border bg-card p-5 text-card-foreground">
            <h2 className="text-base font-semibold">{title}</h2>
            <p className="mt-2 text-sm text-muted-foreground">{empty}</p>
          </section>
        ))}
      </div>
    </div>
  );
}
