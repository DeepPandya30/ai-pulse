"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import useSWR from "swr";

import { NAV_ITEMS } from "@/components/layout/nav-items";
import { useAuth } from "@/hooks/use-auth";
import { cn } from "@/lib/utils";
import type { Category } from "@/types";

export function SidebarNav({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const { user } = useAuth();
  const { data: categories } = useSWR<Category[]>("/categories");
  const items = NAV_ITEMS.filter((i) => !i.auth || user);
  return (
    <nav className="flex flex-col gap-6 text-sm" aria-label="Main">
      <ul className="flex flex-col gap-0.5">
        {items.map(({ href, label, icon: Icon }) => {
          const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
          return (
            <li key={href}>
              <Link
                href={href}
                onClick={onNavigate}
                className={cn(
                  "flex items-center gap-3 rounded-md px-3 py-2 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground",
                  active && "bg-muted font-medium text-foreground",
                )}
              >
                <Icon className="size-4" /> {label}
              </Link>
            </li>
          );
        })}
      </ul>
      <div>
        <p className="px-3 pb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">Topics</p>
        <ul className="flex flex-col gap-0.5">
          {(categories ?? []).map((c) => (
            <li key={c.slug}>
              <Link
                href={`/category/${c.slug}`}
                onClick={onNavigate}
                className={cn(
                  "block rounded-md px-3 py-1.5 text-muted-foreground hover:bg-muted hover:text-foreground",
                  pathname === `/category/${c.slug}` && "bg-muted font-medium text-foreground",
                )}
              >
                {c.name}
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </nav>
  );
}
