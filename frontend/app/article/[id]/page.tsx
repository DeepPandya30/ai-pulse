"use client";

import { ArrowUpRight, Check, Layers, Plus } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useRef } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import { ArticleCard } from "@/components/news/article-card";
import { BookmarkButton } from "@/components/news/bookmark-button";
import { AILabel, CLAIM_HINT, ClaimBadge, ContentTypeBadge, ImportanceBadge } from "@/components/news/labels";
import { Section } from "@/components/news/section";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/news/states";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useAuth } from "@/hooks/use-auth";
import { ApiError } from "@/lib/api";
import { fullDate, hostname } from "@/lib/format";
import { userApi } from "@/services/news";
import type { ArticleCard as Card, ArticleDetail, Followed } from "@/types";

/* eslint-disable @next/next/no-img-element */

const ENTITY_LABEL: Record<string, string> = {
  person: "People", company: "Companies", government_organization: "Government", organization: "Organizations",
  country: "Countries", city: "Cities", product: "Products", financial_instrument: "Markets & instruments", event: "Events", other: "Other",
};

function FollowChip({ name, type, followed, onFollowed }: { name: string; type: string; followed: boolean; onFollowed: () => void }) {
  const { user } = useAuth();
  return (
    <button
      type="button"
      onClick={async () => {
        if (!user) return toast.info("Sign in to follow topics");
        if (followed) return;
        try {
          await userApi.follow(type === "other" ? "topic" : type, name);
          toast.success(`Following ${name}`);
          onFollowed();
        } catch (e) {
          toast.error(e instanceof ApiError ? e.message : "Could not follow");
        }
      }}
      className="inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs transition-colors hover:bg-muted"
      title={followed ? "Following" : `Follow ${name}`}
    >
      {followed ? <Check className="size-3" /> : <Plus className="size-3" />} {name}
    </button>
  );
}

export default function ArticlePage() {
  const { id } = useParams<{ id: string }>();
  const { user } = useAuth();
  const { data: a, error, isLoading } = useSWR<ArticleDetail>(`/articles/${id}`);
  const { data: coverage } = useSWR<Card[]>(a?.story ? `/articles/${id}/coverage` : null);
  const { data: related } = useSWR<Card[]>(a ? `/articles/${id}/related?limit=5` : null);
  const { data: follows, mutate: refetchFollows } = useSWR<Followed[]>(user ? "/entities/followed" : null);
  const started = useRef(0);

  useEffect(() => {
    if (!user || !a) return;
    started.current = Date.now();
    userApi.markRead(a.id).catch(() => undefined);
    return () => {
      const secs = Math.round((Date.now() - started.current) / 1000);
      if (secs > 3) userApi.markRead(a.id, Math.min(secs, 3600)).catch(() => undefined);
    };
  }, [user, a]);

  if (error) return error instanceof ApiError && error.status === 404 ? <EmptyState title="Article not found" /> : <ErrorState error={error} />;
  if (isLoading || !a) return <ListSkeleton rows={2} />;

  const followed = new Set((follows ?? []).map((f) => f.entity_name.toLowerCase()));
  const byType = a.entities.reduce<Record<string, string[]>>((acc, e) => {
    (acc[e.type] ??= []).push(e.name);
    return acc;
  }, {});

  return (
    <article className="mx-auto max-w-3xl space-y-8">
      <header className="space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          {a.content_type && <ContentTypeBadge type={a.content_type} primary={a.is_primary_source} />}
          <ClaimBadge claim={a.claim_type} />
          {a.categories.map((c) => (
            <Link key={c.slug} href={`/category/${c.slug}`}><Badge variant="secondary">{c.name}</Badge></Link>
          ))}
        </div>
        <h1 className="headline text-3xl leading-tight font-semibold sm:text-4xl">{a.title}</h1>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm text-muted-foreground">
          <span className="font-medium text-foreground">{a.source.name}</span>
          {a.content_type === "paper" && a.media?.authors?.length ? (
            <span>by {a.media.authors.slice(0, 8).join(", ")}{a.media.authors.length > 8 ? " et al." : ""}</span>
          ) : a.author && <span>by {a.author}</span>}
          <time dateTime={a.published_at}>
            {fullDate(a.published_at)}
            {a.published_at_estimated && " (retrieval time — the publisher did not provide a date)"}
          </time>
          <ImportanceBadge score={a.importance_score} showLabel />
          <span className="ml-auto flex items-center gap-1">
            <BookmarkButton articleId={a.id} initial={a.is_bookmarked} />
          </span>
        </div>
        <a href={a.original_url} target="_blank" rel="noopener noreferrer" className={buttonVariants()}>
          {a.content_type === "video" ? "Watch" : "Read the original"} on {hostname(a.original_url) || a.source.name} <ArrowUpRight />
        </a>
        {(a.media?.pdf_url || a.media?.code_url || a.media?.hf_url || a.media?.discussion_url) && (
          <div className="flex flex-wrap gap-4 text-sm">
            {a.media.pdf_url && <a className="underline" href={a.media.pdf_url} target="_blank" rel="noopener noreferrer">PDF</a>}
            {a.media.code_url && <a className="underline" href={a.media.code_url} target="_blank" rel="noopener noreferrer">Code</a>}
            {a.media.hf_url && <a className="underline" href={a.media.hf_url} target="_blank" rel="noopener noreferrer">Hugging Face discussion</a>}
            {a.media.discussion_url && <a className="underline" href={a.media.discussion_url} target="_blank" rel="noopener noreferrer">Community discussion</a>}
          </div>
        )}
        {a.claim_type && CLAIM_HINT[a.claim_type] && (
          <p className="text-xs text-muted-foreground" data-testid="claim-hint">{CLAIM_HINT[a.claim_type].hint}</p>
        )}
      </header>

      {a.media?.video_id ? (
        <div className="aspect-video overflow-hidden rounded-xl bg-muted">
          <iframe
            src={`https://www.youtube-nocookie.com/embed/${a.media.video_id}`}
            title={a.title}
            className="size-full"
            allow="accelerometer; encrypted-media; gyroscope; picture-in-picture"
            allowFullScreen
            loading="lazy"
          />
        </div>
      ) : a.image_url && (
        <figure>
          <img src={a.image_url} alt="" referrerPolicy="no-referrer" className="w-full rounded-xl bg-muted object-cover" />
          <figcaption className="mt-1 text-xs text-muted-foreground">Image: {a.source.name}</figcaption>
        </figure>
      )}

      {a.processing_status !== "processed" || !a.medium_summary ? (
        <div className="rounded-xl border p-5 text-sm text-muted-foreground">
          The AI summary for this article is still being generated. Publisher description:
          <p className="mt-2 text-foreground">{a.description}</p>
        </div>
      ) : (
        <section className="space-y-4 rounded-xl border bg-muted/30 p-5" aria-labelledby="ai-summary">
          <div className="flex items-center justify-between gap-2">
            <h2 id="ai-summary" className="font-semibold">Summary</h2>
            <AILabel model={a.ai_model} fallback={a.ai_is_fallback} />
          </div>
          <Tabs defaultValue="medium">
            <TabsList>
              <TabsTrigger value="short">Short</TabsTrigger>
              <TabsTrigger value="medium">Medium</TabsTrigger>
              <TabsTrigger value="detailed">Detailed</TabsTrigger>
            </TabsList>
            <TabsContent value="short" className="prose-news pt-3"><p>{a.short_summary}</p></TabsContent>
            <TabsContent value="medium" className="prose-news pt-3"><p>{a.medium_summary}</p></TabsContent>
            <TabsContent value="detailed" className="prose-news pt-3"><p>{a.detailed_summary}</p></TabsContent>
          </Tabs>
          {a.key_takeaways.length > 0 && (
            <div>
              <h3 className="mb-2 text-sm font-semibold">Key takeaways</h3>
              <ul className="list-disc space-y-1 pl-5 text-sm">{a.key_takeaways.map((t) => <li key={t}>{t}</li>)}</ul>
            </div>
          )}
          {a.importance_reason && <p className="text-xs text-muted-foreground">Why this importance score: {a.importance_reason}</p>}
          <p className="text-xs text-muted-foreground">
            This summary was written by AI from the publisher&apos;s text and is not the publisher&apos;s own wording. Sentiment: {a.sentiment}
            {" "}(describes tone, not accuracy).
          </p>
        </section>
      )}

      {a.entities.length > 0 && (
        <section className="space-y-3">
          <h2 className="font-semibold">People, organizations & places</h2>
          {Object.entries(byType).map(([type, names]) => (
            <div key={type} className="flex flex-wrap items-center gap-2">
              <span className="w-full text-xs text-muted-foreground sm:w-40">{ENTITY_LABEL[type] ?? type}</span>
              {names.map((n) => (
                <FollowChip key={n} name={n} type={type} followed={followed.has(n.toLowerCase())} onFollowed={() => refetchFollows()} />
              ))}
            </div>
          ))}
        </section>
      )}

      {a.keywords.length > 0 && (
        <section className="flex flex-wrap gap-2">
          {a.keywords.map((k) => (
            <Link key={k} href={`/search?q=${encodeURIComponent(k)}`}><Badge variant="outline">#{k}</Badge></Link>
          ))}
        </section>
      )}

      {a.story && (
        <Section title="Other coverage of this event" href={`/story/${a.story.id}`} description={`${a.story.source_count} publishers · ${a.story.article_count} articles`}>
          <div className="divide-y">{coverage?.map((c) => <ArticleCard key={c.id} article={c} variant="compact" />)}</div>
          <Link href={`/story/${a.story.id}`} className={buttonVariants({ variant: "outline", className: "mt-2" })}>
            <Layers /> Compare how publishers covered it
          </Link>
        </Section>
      )}

      {related && related.length > 0 && (
        <Section title="Related stories">
          <div className="divide-y">{related.map((r) => <ArticleCard key={r.id} article={r} variant="compact" />)}</div>
        </Section>
      )}
    </article>
  );
}
