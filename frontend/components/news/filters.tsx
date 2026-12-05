"use client";

import useSWR from "swr";

import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { SourceBrief } from "@/types";

export type Sort = "latest" | "trending" | "important" | "discussed";

export interface FilterState {
  sort: Sort;
  sourceId: string;
  dateFrom: string;
  dateTo: string;
}

export const DEFAULT_FILTERS: FilterState = { sort: "latest", sourceId: "", dateFrom: "", dateTo: "" };

export function filterQuery(f: FilterState): Record<string, string | undefined> {
  return {
    sort: f.sort,
    source_id: f.sourceId || undefined,
    date_from: f.dateFrom ? new Date(f.dateFrom).toISOString() : undefined,
    date_to: f.dateTo ? new Date(`${f.dateTo}T23:59:59`).toISOString() : undefined,
  };
}

export function SortTabs({ value, onChange }: { value: Sort; onChange: (v: Sort) => void }) {
  return (
    <Tabs value={value} onValueChange={(v) => onChange(v as Sort)}>
      <TabsList>
        <TabsTrigger value="latest">Latest</TabsTrigger>
        <TabsTrigger value="trending">Trending</TabsTrigger>
        <TabsTrigger value="important">Most important</TabsTrigger>
        <TabsTrigger value="discussed">Most discussed</TabsTrigger>
      </TabsList>
    </Tabs>
  );
}

const selectClass = "h-8 rounded-lg border border-input bg-background px-2 text-sm";

export function FilterBar({ value, onChange, showSort = true }: { value: FilterState; onChange: (f: FilterState) => void; showSort?: boolean }) {
  const { data: sources } = useSWR<SourceBrief[]>("/sources");
  return (
    <div className="mb-4 flex flex-wrap items-end gap-3">
      {showSort && <SortTabs value={value.sort} onChange={(sort) => onChange({ ...value, sort })} />}
      <div className="flex flex-col gap-1">
        <Label htmlFor="f-source" className="text-xs text-muted-foreground">Source</Label>
        <select id="f-source" className={selectClass} value={value.sourceId} onChange={(e) => onChange({ ...value, sourceId: e.target.value })}>
          <option value="">All sources</option>
          {sources?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
      </div>
      <div className="flex flex-col gap-1">
        <Label htmlFor="f-from" className="text-xs text-muted-foreground">From</Label>
        <Input id="f-from" type="date" className="h-8 w-36" value={value.dateFrom} onChange={(e) => onChange({ ...value, dateFrom: e.target.value })} />
      </div>
      <div className="flex flex-col gap-1">
        <Label htmlFor="f-to" className="text-xs text-muted-foreground">To</Label>
        <Input id="f-to" type="date" className="h-8 w-36" value={value.dateTo} onChange={(e) => onChange({ ...value, dateTo: e.target.value })} />
      </div>
    </div>
  );
}
