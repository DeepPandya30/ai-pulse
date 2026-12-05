"use client";

import { useState } from "react";

import { PageHeader } from "@/components/news/section";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/news/states";
import { ModelRow } from "@/components/pulse/widgets";
import { Button } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { usePaged } from "@/hooks/use-paged";
import type { AIModel } from "@/types";

export default function ModelsPage() {
  const [filter, setFilter] = useState<"all" | "open" | "closed">("all");
  const path = `/models${filter === "all" ? "" : `?open_weight=${filter === "open"}`}`;
  const { items, error, isLoading, hasMore, loadMore, isLoadingMore } = usePaged<AIModel>(path, 30);
  return (
    <div>
      <PageHeader
        title="Model tracker"
        description="New models as listed by OpenRouter and Hugging Face. Specs come from the registries; benchmark claims are shown only with their source."
      >
        <Tabs value={filter} onValueChange={(v) => setFilter(v as typeof filter)}>
          <TabsList>
            <TabsTrigger value="all">All</TabsTrigger>
            <TabsTrigger value="open">Open weights</TabsTrigger>
            <TabsTrigger value="closed">Closed</TabsTrigger>
          </TabsList>
        </Tabs>
      </PageHeader>
      {error && <ErrorState error={error} />}
      {isLoading && <ListSkeleton />}
      {!isLoading && !error && items.length === 0 && <EmptyState title="No models yet">Registries are checked every few hours.</EmptyState>}
      <div className="divide-y">{items.map((m) => <ModelRow key={m.id} m={m} />)}</div>
      {hasMore && <div className="flex justify-center pt-4"><Button variant="outline" onClick={loadMore} disabled={isLoadingMore}>Load more</Button></div>}
    </div>
  );
}
