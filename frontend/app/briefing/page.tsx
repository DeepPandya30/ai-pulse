"use client";

import { useState } from "react";
import useSWR from "swr";

import { PageHeader } from "@/components/news/section";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/news/states";
import { BriefingView } from "@/components/pulse/widgets";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { fullDate } from "@/lib/format";
import type { Briefing } from "@/types";

export default function BriefingPage() {
  const [edition, setEdition] = useState<"morning" | "evening">(() => (new Date().getHours() >= 15 ? "evening" : "morning"));
  const { data, error, isLoading } = useSWR<Briefing>(`/ai/daily-briefing?edition=${edition}`);
  const empty = data && data.sections.every((s) => s.items.length === 0);
  return (
    <div className="space-y-8">
      <PageHeader
        title={`AI ${edition} briefing`}
        description={data ? `Covering ${fullDate(data.window_start)} to ${fullDate(data.window_end)}. Every item links to its sources.` : undefined}
      >
        <Tabs value={edition} onValueChange={(v) => setEdition(v as "morning" | "evening")}>
          <TabsList>
            <TabsTrigger value="morning">Morning</TabsTrigger>
            <TabsTrigger value="evening">Evening</TabsTrigger>
          </TabsList>
        </Tabs>
      </PageHeader>
      {error && <ErrorState error={error} />}
      {isLoading && <ListSkeleton />}
      {empty && <EmptyState title="Nothing in the briefing yet">Come back after the next ingestion run.</EmptyState>}
      {data && !empty && <BriefingView b={data} />}
    </div>
  );
}
