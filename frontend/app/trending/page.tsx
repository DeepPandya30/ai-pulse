"use client";

import { ArticleList } from "@/components/news/article-list";
import { PageHeader, Section } from "@/components/news/section";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/news/states";
import { StoryCard } from "@/components/news/story-card";
import { Button } from "@/components/ui/button";
import { usePaged } from "@/hooks/use-paged";
import type { Story } from "@/types";

export default function TrendingPage() {
  const { items, error, isLoading, hasMore, loadMore } = usePaged<Story>("/stories?sort=trending", 10);
  return (
    <div className="space-y-10">
      <PageHeader title="Trending" description="AI developments gaining the most coverage across sources in the last 48 hours." />
      <Section title="Most-covered stories">
        {error && <ErrorState error={error} />}
        {isLoading && <ListSkeleton rows={2} />}
        {!isLoading && !items.length && <EmptyState title="No multi-source stories yet" />}
        <div className="grid gap-4 pt-2 md:grid-cols-2">{items.map((s) => <StoryCard key={s.id} story={s} />)}</div>
        {hasMore && <div className="flex justify-center pt-4"><Button variant="outline" onClick={loadMore}>More stories</Button></div>}
      </Section>
      <Section title="Trending articles">
        <ArticleList path="/articles/trending" />
      </Section>
    </div>
  );
}
