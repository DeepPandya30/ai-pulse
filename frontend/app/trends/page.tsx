"use client";

import { useState } from "react";
import useSWR from "swr";

import { PageHeader, Section } from "@/components/news/section";
import { ErrorState, ListSkeleton } from "@/components/news/states";
import { TrendRow } from "@/components/pulse/widgets";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { Trends } from "@/types";

export default function TrendsPage() {
  const [window, setWindow] = useState<"day" | "week" | "month">("week");
  const { data, error } = useSWR<Trends>(`/trends?window=${window}`);
  const types = data ? Object.entries(data.volume_by_type).sort((a, b) => b[1] - a[1]) : [];
  const total = types.reduce((n, [, v]) => n + v, 0) || 1;
  return (
    <div className="space-y-8">
      <PageHeader title="AI trends" description={data?.note}>
        <Tabs value={window} onValueChange={(v) => setWindow(v as typeof window)}>
          <TabsList>
            <TabsTrigger value="day">Today</TabsTrigger>
            <TabsTrigger value="week">This week</TabsTrigger>
            <TabsTrigger value="month">This month</TabsTrigger>
          </TabsList>
        </Tabs>
      </PageHeader>
      {error && <ErrorState error={error} />}
      {!data && !error && <ListSkeleton />}
      {data && (
        <div className="grid gap-10 lg:grid-cols-[2fr_1fr]">
          <Section title="Rising names" description="Companies, models, tools and people by mentions, source breadth and growth vs. the previous period">
            <div className="divide-y">{data.entities.map((t, i) => <TrendRow key={t.entity_id} t={t} rank={i + 1} />)}</div>
          </Section>
          <div className="space-y-10">
            <Section title="Topics">
              <ul className="divide-y text-sm">
                {data.topics.map((t) => (
                  <li key={t.slug} className="flex justify-between py-2">
                    <a href={`/category/${t.slug}`} className="hover:underline">{t.name}</a>
                    <span className="text-muted-foreground">{t.count} <span className="text-xs">(×{t.growth})</span></span>
                  </li>
                ))}
              </ul>
            </Section>
            <Section title="Activity by type">
              <ul className="space-y-2 text-sm">
                {types.map(([k, v]) => (
                  <li key={k}>
                    <div className="flex justify-between"><span className="capitalize">{k.replace("_", " ")}</span><span className="text-muted-foreground">{v}</span></div>
                    <div className="h-1.5 rounded bg-muted"><div className="h-1.5 rounded bg-foreground/70" style={{ width: `${(v / total) * 100}%` }} /></div>
                  </li>
                ))}
              </ul>
            </Section>
          </div>
        </div>
      )}
    </div>
  );
}
