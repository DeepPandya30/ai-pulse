"use client";

import { Flame, Star } from "lucide-react";
import Link from "next/link";
import useSWR from "swr";

import { Skeleton } from "@/components/ui/skeleton";
import { timeAgo } from "@/lib/format";
import type { Briefing, Page, Story } from "@/types";

export function RightRail() {
  const { data: stories, isLoading } = useSWR<Page<Story>>("/stories?sort=trending&limit=6");
  const { data: briefing } = useSWR<Briefing>("/ai/daily-briefing");
  const top = briefing?.sections.find((s) => s.key === "top")?.items.slice(0, 4) ?? [];
  return (
    <div className="flex flex-col gap-8">
      <section aria-labelledby="trending-stories">
        <h2 id="trending-stories" className="mb-3 flex items-center gap-2 text-sm font-semibold">
          <Flame className="size-4 text-orange-500" /> Trending stories
        </h2>
        {isLoading && <div className="space-y-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-12" />)}</div>}
        <ol className="space-y-4">
          {stories?.items.map((s, i) => (
            <li key={s.id} className="flex gap-3">
              <span className="font-serif text-xl leading-none text-muted-foreground tabular-nums">{i + 1}</span>
              <div className="min-w-0">
                <Link href={`/story/${s.id}`} className="line-clamp-3 text-sm leading-snug font-medium hover:underline">
                  {s.title}
                </Link>
                <p className="mt-1 text-xs text-muted-foreground">
                  {s.source_count} sources · {s.article_count} articles · {timeAgo(s.last_updated_at)}
                </p>
              </div>
            </li>
          ))}
          {stories && stories.items.length === 0 && (
            <li className="text-sm text-muted-foreground">Stories appear once several sources cover the same development.</li>
          )}
        </ol>
      </section>
      <section aria-labelledby="briefing-teaser" className="rounded-xl border p-4">
        <h2 id="briefing-teaser" className="mb-3 flex items-center gap-2 text-sm font-semibold">
          <Star className="size-4 text-amber-500" /> Daily briefing
        </h2>
        <ul className="space-y-3">
          {top.map((a) => (
            <li key={a.article_id}>
              <Link href={`/article/${a.article_id}`} className="line-clamp-2 text-sm leading-snug hover:underline">{a.title}</Link>
              <p className="text-xs text-muted-foreground">{a.source}</p>
            </li>
          ))}
        </ul>
        <Link href="/briefing" className="mt-4 inline-block text-sm font-medium underline-offset-4 hover:underline">
          Read the full briefing →
        </Link>
      </section>
    </div>
  );
}
