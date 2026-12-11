import { BottomNav, SideNav } from "@/components/layout/app-nav";

export default function AppLayout({ children }: LayoutProps<"/">) {
  return (
    <div className="min-h-dvh md:flex">
      <SideNav />
      <main className="min-w-0 flex-1 px-4 py-6 pb-24 md:px-10 md:py-10">
        <div className="mx-auto max-w-3xl">{children}</div>
      </main>
      <BottomNav />
    </div>
  );
}
