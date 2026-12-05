"use client";

import type { ReactNode } from "react";

import { ArticleCard } from "@/components/news/article-card";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/news/states";
import { Button } from "@/components/ui/button";
import { usePaged } from "@/hooks/use-paged";
import type { ArticleCard as Article } from "@/types";

export function ArticleList({ path, empty, limit = 20, featuredFirst = false }: {
  path: string | null;
  empty?: ReactNode;
  limit?: number;
  featuredFirst?: boolean;
}) {
  const { items, error, isLoading, hasMore, loadMore, isLoadingMore } = usePaged<Article>(path, limit);
  if (error) return <ErrorState error={error} />;
  if (isLoading) return <ListSkeleton />;
  if (!items.length) return <>{empty ?? <EmptyState title="No articles yet">New articles appear as sources are fetched.</EmptyState>}</>;
  return (
    <div>
      <div className="divide-y">
        {items.map((a, i) => (
          <ArticleCard key={a.id} article={a} variant={featuredFirst && i === 0 && a.image_url ? "featured" : "default"} />
        ))}
      </div>
      {hasMore && (
        <div className="flex justify-center pt-4">
          <Button variant="outline" onClick={loadMore} disabled={isLoadingMore}>
            {isLoadingMore ? "Loading…" : "Load more"}
          </Button>
        </div>
      )}
    </div>
  );
}
