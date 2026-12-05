"use client";

import { Zap } from "lucide-react";
import Link from "next/link";
import useSWR from "swr";

import { ArticleCard } from "@/components/news/article-card";
import { Section } from "@/components/news/section";
import { ErrorState, ListSkeleton } from "@/components/news/states";
import { StoryCard } from "@/components/news/story-card";
import { BriefingView, ModelRow, RepoRow, TrendRow } from "@/components/pulse/widgets";
import { SearchBox } from "@/components/search/search-box";
import { buttonVariants } from "@/components/ui/button";
import { useAuth } from "@/hooks/use-auth";
import type { AIModel, ArticleCard as Article, Briefing, Page, Repo, Story, Trends } from "@/types";

function Strip({ title, href, path, description }: { title: string; href: string; path: string; description?: string }) {
  const { data, error } = useSWR<Page<Article>>(path);
  if (error) return null;
  return (
    <Section title={title} href={href} description={description}>
      {!data ? <ListSkeleton rows={2} /> : data.items.length === 0 ? (
        <p className="py-3 text-sm text-muted-foreground">Nothing new yet.</p>
      ) : (
        <div className="grid gap-x-8 sm:grid-cols-2">{data.items.map((a) => <ArticleCard key={a.id} article={a} variant="compact" />)}</div>
      )}
    </Section>
  );
}

export default function HomePage() {
  const { user } = useAuth();
  const breaking = useSWR<Page<Article>>("/articles?sort=important&exclude_type=social_post&exclude_type=discussion&limit=3");
  const stories = useSWR<Page<Story>>("/stories?sort=important&limit=4");
  const models = useSWR<{ items: AIModel[] }>("/models?limit=6");
  const repos = useSWR<{ items: Repo[]; note: string }>("/repositories?platform=github&sort=recent&limit=6");
  const trends = useSWR<Trends>("/trends?window=week");
  const briefing = useSWR<Briefing>("/briefings/latest");
  const stats = useSWR<{ articles: number; sources: number }>("/stats");

  return (
    <div className="space-y-12">
      <section className="space-y-5 rounded-2xl border bg-gradient-to-b from-muted/60 to-background px-6 py-10 text-center">
        <h1 className="headline text-4xl font-semibold sm:text-5xl">Everything happening in AI.</h1>
        <p className="mx-auto max-w-2xl text-muted-foreground">
          AI Pulse follows {stats.data ? stats.data.sources : "100+"} labs, researchers, papers, model registries, developer tools and
          open-source projects, and separates official announcements from reports, research from marketing, and rumors from facts.
        </p>
        <div className="mx-auto max-w-2xl"><SearchBox size="lg" /></div>
        {!user && (
          <div className="flex justify-center gap-2">
            <Link href="/register" className={buttonVariants()}>Follow models &amp; labs</Link>
            <Link href="/assistant" className={buttonVariants({ variant: "outline" })}>Ask AI Pulse</Link>
          </div>
        )}
      </section>

      <Section title="Breaking" href="/latest?sort=important" description="The most significant AI developments of the last 48 hours">
        {breaking.error && <ErrorState error={breaking.error} />}
        {!breaking.data && !breaking.error && <ListSkeleton rows={2} />}
        <div className="divide-y">
          {breaking.data?.items.map((a, i) => (
            <div key={a.id} className="flex gap-2">
              {i === 0 && <Zap className="mt-6 size-4 shrink-0 text-amber-500" aria-hidden />}
              <div className="min-w-0 flex-1"><ArticleCard article={a} /></div>
            </div>
          ))}
        </div>
      </Section>

      <Section title="Top stories" href="/trending" description="Developments covered by several sources">
        {!stories.data && !stories.error && <ListSkeleton rows={2} />}
        <div className="grid gap-4 pt-2 md:grid-cols-2">{stories.data?.items.map((s) => <StoryCard key={s.id} story={s} />)}</div>
      </Section>

      {user && (
        <Strip title="For you" href="/dashboard" path="/feed?limit=4" description="From the labs, models and people you follow" />
      )}

      <div className="grid gap-10 lg:grid-cols-2">
        <Section title="Model releases" href="/models" description="From OpenRouter and Hugging Face registries">
          {!models.data ? <ListSkeleton rows={3} /> : <div className="divide-y">{models.data.items.map((m) => <ModelRow key={m.id} m={m} />)}</div>}
        </Section>
        <Section title="Trending in AI" href="/trends" description="Most-covered names this week">
          {!trends.data ? <ListSkeleton rows={3} /> : (
            <div className="divide-y">{trends.data.entities.slice(0, 8).map((t, i) => <TrendRow key={t.entity_id} t={t} rank={i + 1} />)}</div>
          )}
        </Section>
      </div>

      <Strip title="Research radar" href="/research" path="/articles?content_type=paper&sort=important&limit=4" description="Papers the community is upvoting" />
      <Strip title="Official announcements" href="/latest?primary_only=true" path="/articles?primary_only=true&exclude_type=tool_update&limit=4" />
      <Strip title="Developer tools & releases" href="/tools" path="/articles?content_type=tool_update&limit=4" />

      <Section title="GitHub trending" href="/open-source" description={repos.data?.note ?? "New AI repositories gaining stars"}>
        {!repos.data ? <ListSkeleton rows={3} /> : <div className="grid gap-x-8 divide-y sm:grid-cols-2 sm:divide-y-0">{repos.data.items.map((r) => <RepoRow key={r.id} r={r} />)}</div>}
      </Section>

      <Strip title="Business & funding" href="/category/business" path="/categories/business/articles?sort=important&limit=4" />
      <Strip title="Policy & safety" href="/category/policy" path="/categories/policy/articles?sort=important&limit=4" />
      <Strip title="Videos & podcasts" href="/videos" path="/articles?content_type=video&content_type=podcast&limit=4" />

      {briefing.data && (
        <Section title={`${briefing.data.edition === "morning" ? "Morning" : "Evening"} briefing`} href="/briefing">
          <BriefingView b={briefing.data} compactView />
        </Section>
      )}
    </div>
  );
}
