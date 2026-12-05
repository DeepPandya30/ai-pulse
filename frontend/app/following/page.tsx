"use client";

import { Plus, X } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import { RequireAuth } from "@/components/layout/require-auth";
import { ArticleList } from "@/components/news/article-list";
import { PageHeader, Section } from "@/components/news/section";
import { EmptyState } from "@/components/news/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api";
import { userApi } from "@/services/news";
import type { Followed } from "@/types";

const TYPES = [
  ["organization", "Company / lab"], ["model", "Model"], ["person", "Researcher / person"], ["tool", "Tool / framework"],
  ["product", "Product"], ["chip", "Chip / hardware"], ["benchmark", "Benchmark"], ["policy", "Policy / regulation"],
  ["topic", "Topic"],
] as const;

export default function FollowingPage() {
  const { data: follows, mutate } = useSWR<Followed[]>("/entities/followed");
  const { data: popular } = useSWR<{ name: string; type: string; mentions: number }[]>("/entities/popular?limit=16");
  const [name, setName] = useState("");
  const [type, setType] = useState<string>("organization");
  const [feedKey, setFeedKey] = useState(0);

  async function follow(entityType: string, entityName: string) {
    try {
      await userApi.follow(entityType, entityName);
      await mutate();
      setFeedKey((k) => k + 1);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not follow");
    }
  }

  const followedNames = new Set(follows?.map((f) => f.entity_name.toLowerCase()));
  return (
    <RequireAuth>
      <PageHeader title="Following" description="Follow companies, people, countries, technologies, industries, instruments and events." />
      <form className="mb-4 flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); if (name.trim()) { void follow(type, name.trim()); setName(""); } }}>
        <select className="h-8 rounded-lg border bg-background px-2 text-sm" value={type} onChange={(e) => setType(e.target.value)} aria-label="Type">
          {TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Nvidia, India, Bitcoin" className="max-w-xs" aria-label="Name to follow" />
        <Button type="submit" variant="outline"><Plus /> Follow</Button>
      </form>
      <div className="mb-6 flex flex-wrap gap-2">
        {follows?.map((f) => (
          <span key={f.id} className="inline-flex items-center gap-1 rounded-full bg-muted py-1 pr-1 pl-3 text-sm">
            {f.entity_name}
            <Button variant="ghost" size="icon-xs" aria-label={`Unfollow ${f.entity_name}`} onClick={async () => { await userApi.unfollow(f.id); await mutate(); setFeedKey((k) => k + 1); }}>
              <X />
            </Button>
          </span>
        ))}
      </div>
      {popular && popular.length > 0 && (
        <div className="mb-8">
          <p className="mb-2 text-xs font-medium tracking-wide text-muted-foreground uppercase">In the news this week</p>
          <div className="flex flex-wrap gap-2">
            {popular.filter((p) => !followedNames.has(p.name.toLowerCase())).map((p) => (
              <button key={`${p.type}-${p.name}`} type="button" onClick={() => follow(p.type, p.name)} className="inline-flex items-center gap-1 rounded-full border px-3 py-1 text-xs hover:bg-muted">
                <Plus className="size-3" /> {p.name} <span className="text-muted-foreground">{p.mentions}</span>
              </button>
            ))}
          </div>
        </div>
      )}
      <Section title="Your following feed">
        <ArticleList key={feedKey} path={follows?.length ? "/entities/feed" : null} empty={<EmptyState title="No matching articles yet" />} />
        {follows && follows.length === 0 && <EmptyState title="You aren't following anything yet" />}
      </Section>
    </RequireAuth>
  );
}
