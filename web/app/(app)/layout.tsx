import { Suspense } from "react";

import { BottomNav, SideNav } from "@/components/layout/app-nav";
import { SourceLink } from "@/components/layout/source-link";

// 내비게이션은 usePathname(요청 시점 값)을 쓰므로, 동적 경로(/documents/[id])도 미리 렌더링되도록 Suspense로 감싼다.
export default function AppLayout({ children }: LayoutProps<"/">) {
  return (
    <div className="min-h-dvh md:flex">
      <Suspense fallback={null}>
        <SideNav />
      </Suspense>
      <main className="min-w-0 flex-1 px-4 py-6 pb-24 md:px-10 md:py-10">
        <div className="mx-auto max-w-5xl">{children}</div>
        <SourceLink className="mx-auto mt-10 max-w-5xl" />
      </main>
      <Suspense fallback={null}>
        <BottomNav />
      </Suspense>
    </div>
  );
}
