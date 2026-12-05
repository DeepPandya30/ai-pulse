"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { Header } from "@/components/layout/header";
import { RightRail } from "@/components/layout/right-rail";
import { SidebarNav } from "@/components/layout/sidebar";

const BARE = ["/login", "/register", "/forgot-password", "/reset-password", "/verify-email"];

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const bare = BARE.some((p) => pathname.startsWith(p));
  const wide = pathname.startsWith("/admin") || pathname.startsWith("/story") || pathname.startsWith("/assistant");
  return (
    <>
      <Header />
      {bare ? (
        <main className="mx-auto flex min-h-[calc(100vh-3.5rem)] max-w-md items-center px-4 py-10">{children}</main>
      ) : (
        <div className="mx-auto flex max-w-[1400px] gap-8 px-4">
          <aside className="sticky top-14 hidden h-[calc(100vh-3.5rem)] w-56 shrink-0 overflow-y-auto py-6 lg:block">
            <SidebarNav />
          </aside>
          <main className="min-w-0 flex-1 py-6">{children}</main>
          {!wide && (
            <aside className="sticky top-14 hidden h-[calc(100vh-3.5rem)] w-72 shrink-0 overflow-y-auto py-6 xl:block">
              <RightRail />
            </aside>
          )}
        </div>
      )}
      <footer className="mt-12 border-t py-6 text-center text-xs text-muted-foreground">
        AI Pulse aggregates AI news, research, releases and posts with links to every original source. AI summaries are labelled and may contain errors —
        always check the original article.
      </footer>
    </>
  );
}
