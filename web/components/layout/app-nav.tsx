"use client";

import { BookMarked, ChartColumn, FileText, House, RotateCw } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { LogoutButton } from "@/components/auth/logout-button";
import { Mascot } from "@/components/mascot";
import { cn } from "@/lib/utils";

const NAV_ITEMS = [
  { href: "/", label: "홈", icon: House },
  { href: "/documents", label: "문서", icon: FileText },
  { href: "/vocabulary", label: "단어장", icon: BookMarked },
  { href: "/review", label: "복습", icon: RotateCw },
  { href: "/stats", label: "학습 통계", icon: ChartColumn },
];

function useIsActive() {
  const pathname = usePathname();
  return (href: string) => (href === "/" ? pathname === "/" : pathname.startsWith(href));
}

/** PC(md 이상) 좌측 내비게이션 */
export function SideNav() {
  const isActive = useIsActive();
  const itemClass =
    "flex min-h-11 w-full items-center gap-3 rounded-lg px-3 text-sm font-medium transition-colors hover:bg-sidebar-accent focus-visible:ring-3 focus-visible:ring-ring/50 outline-none";

  return (
    <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 flex-col border-r bg-sidebar p-4 text-sidebar-foreground md:flex">
      <p className="flex items-center gap-2.5 px-3 py-2 text-lg font-semibold">
        <Mascot variant="glasses" className="h-4 w-7" />
        BariRead
      </p>
      <nav aria-label="주 메뉴" className="mt-4">
        <ul className="flex flex-col gap-1">
          {NAV_ITEMS.map(({ href, label, icon: Icon }) => (
            <li key={href}>
              <Link
                href={href}
                aria-current={isActive(href) ? "page" : undefined}
                className={cn(itemClass, isActive(href) && "bg-sidebar-accent text-sidebar-accent-foreground")}
              >
                <Icon aria-hidden className="size-5" />
                {label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      <LogoutButton className={cn(itemClass, "mt-auto")} />
    </aside>
  );
}

/** 모바일(md 미만) 하단 탭 내비게이션 */
export function BottomNav() {
  const isActive = useIsActive();
  const itemClass =
    "flex min-h-14 flex-1 flex-col items-center justify-center gap-1 text-xs font-medium outline-none focus-visible:ring-3 focus-visible:ring-ring/50";

  return (
    <nav
      aria-label="하단 메뉴"
      className="fixed inset-x-0 bottom-0 z-10 flex border-t bg-background pb-[env(safe-area-inset-bottom)] md:hidden"
    >
      {NAV_ITEMS.map(({ href, label, icon: Icon }) => (
        <Link
          key={href}
          href={href}
          aria-current={isActive(href) ? "page" : undefined}
          className={cn(itemClass, isActive(href) ? "text-foreground" : "text-muted-foreground")}
        >
          <Icon aria-hidden className="size-5" />
          {label}
        </Link>
      ))}
      <LogoutButton className={cn(itemClass, "text-muted-foreground")} />
    </nav>
  );
}
