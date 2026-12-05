"use client";

import { useState } from "react";
import useSWR from "swr";

import { ArticleList } from "@/components/news/article-list";
import { PageHeader, Section } from "@/components/news/section";
import { ErrorState, ListSkeleton } from "@/components/news/states";
import { RepoRow } from "@/components/pulse/widgets";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { Repo } from "@/types";

export default function OpenSourcePage() {
  const [tab, setTab] = useState<"github" | "huggingface">("github");
  const { data, error } = useSWR<{ items: Repo[]; note: string }>(`/repositories?platform=${tab}&sort=stars&limit=50`);
  return (
    <div className="space-y-8">
      <PageHeader title="Open source" description={data?.note ?? "AI repositories, models and datasets gaining traction."}>
        <Tabs value={tab} onValueChange={(v) => setTab(v as typeof tab)}>
          <TabsList>
            <TabsTrigger value="github">GitHub</TabsTrigger>
            <TabsTrigger value="huggingface">Hugging Face</TabsTrigger>
          </TabsList>
        </Tabs>
      </PageHeader>
      {error && <ErrorState error={error} />}
      {!data && !error && <ListSkeleton />}
      <div className="divide-y">{data?.items.map((r) => <RepoRow key={r.id} r={r} />)}</div>
      <Section title="New repositories announced">
        <ArticleList path="/articles?content_type=repository" limit={10} />
      </Section>
    </div>
  );
}
