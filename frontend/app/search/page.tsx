"use client";

import { Bot } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import useSWR from "swr";

import { ArticleList } from "@/components/news/article-list";
import { DEFAULT_FILTERS, FilterBar, filterQuery, type FilterState } from "@/components/news/filters";
import { PageHeader } from "@/components/news/section";
import { EmptyState } from "@/components/news/states";
import { SearchBox } from "@/components/search/search-box";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { qs } from "@/lib/api";
import type { Category } from "@/types";

type Mode = "hybrid" | "keyword" | "semantic";

function SearchResults() {
  const params = useSearchParams();
  const q = params.get("q") ?? "";
  const [mode, setMode] = useState<Mode>("hybrid");
  const [category, setCategory] = useState("");
  const [entity, setEntity] = useState(params.get("entity") ?? "");
  const [filters, setFilters] = useState<FilterState>(DEFAULT_FILTERS);
  const { data: categories } = useSWR<Category[]>("/categories");
  const { sort: _sort, ...dateAndSource } = filterQuery(filters);
  void _sort;
  const path = q.length >= 2 ? `/search${qs({ q, mode, category, entity, ...dateAndSource })}` : null;

  return (
    <>
      <PageHeader title="Search" description="Keyword and semantic search across every item AI Pulse has collected." />
      <SearchBox key={q} initial={q} size="lg" className="mb-4" />
      {q.length >= 2 && (
        <p className="mb-4 text-sm text-muted-foreground">
          Want a synthesized answer instead of a list?{" "}
          <Link href={`/assistant?q=${encodeURIComponent(q)}`} className="inline-flex items-center gap-1 font-medium text-foreground underline underline-offset-4">
            <Bot className="size-3.5" /> Ask AI Pulse
          </Link>
        </p>
      )}
      <div className="mb-2 flex flex-wrap items-end gap-3">
        <Tabs value={mode} onValueChange={(v) => setMode(v as Mode)}>
          <TabsList>
            <TabsTrigger value="hybrid">Best match</TabsTrigger>
            <TabsTrigger value="keyword">Keyword</TabsTrigger>
            <TabsTrigger value="semantic">Semantic</TabsTrigger>
          </TabsList>
        </Tabs>
        <div className="flex flex-col gap-1">
          <Label htmlFor="s-cat" className="text-xs text-muted-foreground">Category</Label>
          <select id="s-cat" className="h-8 rounded-lg border border-input bg-background px-2 text-sm" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">All categories</option>
            {categories?.map((c) => <option key={c.slug} value={c.slug}>{c.name}</option>)}
          </select>
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="s-ent" className="text-xs text-muted-foreground">Entity</Label>
          <Input id="s-ent" className="h-8 w-44" placeholder="e.g. Nvidia" value={entity} onChange={(e) => setEntity(e.target.value)} />
        </div>
      </div>
      <FilterBar value={filters} onChange={setFilters} showSort={false} />
      {path ? (
        <ArticleList path={path} empty={<EmptyState title={`No results for “${q}”`}>Try fewer words, another mode, or remove filters.</EmptyState>} />
      ) : (
        <EmptyState title="Type at least two characters to search" />
      )}
    </>
  );
}

export default function SearchPage() {
  return <Suspense><SearchResults /></Suspense>;
}
