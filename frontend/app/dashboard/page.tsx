"use client";

import Link from "next/link";

import { ArticleList } from "@/components/news/article-list";
import { PageHeader } from "@/components/news/section";
import { EmptyState } from "@/components/news/states";
import { RequireAuth } from "@/components/layout/require-auth";

export default function DashboardPage() {
  return (
    <RequireAuth>
      <PageHeader
        title="For you"
        description={<>Ranked transparently by your interests, followed topics, reading history, importance and recency. <Link href="/profile#interests" className="underline">Change interests</Link>.</>}
      />
      <ArticleList
        path="/feed"
        empty={<EmptyState title="Nothing to recommend yet">Pick a few <Link className="underline" href="/profile#interests">interests</Link> or follow topics to personalize your feed.</EmptyState>}
      />
    </RequireAuth>
  );
}
