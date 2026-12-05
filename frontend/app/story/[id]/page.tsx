"use client";

import { ArrowUpRight } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import type { ReactNode } from "react";
import useSWR from "swr";

import { ArticleCard } from "@/components/news/article-card";
import { AILabel } from "@/components/news/labels";
import { PageHeader, Section } from "@/components/news/section";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/news/states";
import { Skeleton } from "@/components/ui/skeleton";
import { fullDate, timeAgo } from "@/lib/format";
import type { Comparison, StoryDetail } from "@/types";

function Block({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <div className="rounded-xl border p-4">
      <h3 className="font-semibold">{title}</h3>
      {hint && <p className="mb-2 text-xs text-muted-foreground">{hint}</p>}
      {children}
    </div>
  );
}

export default function StoryPage() {
  const { id } = useParams<{ id: string }>();
  const { data: story, error } = useSWR<StoryDetail>(`/stories/${id}`);
  const { data: comparison, error: cmpError, isLoading: cmpLoading } = useSWR<Comparison>(
    story && story.article_count >= 2 ? `/ai/stories/${id}/comparison` : null,
  );
  if (error) return <ErrorState error={error} />;
  if (!story) return <ListSkeleton rows={3} />;

  const pub = Object.fromEntries(story.articles.map((a) => [a.id, a.source.name]));
  // Group cited articles by publisher: one chip per outlet, linking to its first cited article.
  const cite = (ids: number[]) => {
    const groups = new Map<string, number[]>();
    for (const i of ids) {
      const name = pub[i] ?? `#${i}`;
      groups.set(name, [...(groups.get(name) ?? []), i]);
    }
    return (
      <span className="ml-1 inline-flex flex-wrap gap-1">
        {[...groups].map(([name, list]) => (
          <Link key={name} href={`/article/${list[0]}`} title={`${list.length} article(s) from ${name}`}
            className="rounded bg-muted px-1.5 text-[11px] text-muted-foreground hover:text-foreground">
            {name}{list.length > 1 ? ` ×${list.length}` : ""}
          </Link>
        ))}
      </span>
    );
  };
  const c = comparison ?? story.comparison;

  return (
    <div className="space-y-10">
      <PageHeader
        title={c?.story_title ?? story.title}
        description={`${story.source_count} publishers · ${story.article_count} articles · first reported ${fullDate(story.first_published_at)} · updated ${timeAgo(story.last_updated_at)}`}
      />

      <section className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <div className="flex items-center justify-between">
            <h2 className="headline text-xl font-semibold">How publishers covered it</h2>
            {c && <AILabel model={c.ai_model} fallback={c.is_fallback} />}
          </div>
          {cmpLoading && !c && <Skeleton className="h-40" />}
          {cmpError && !c && <ErrorState error={cmpError} />}
          {c && (
            <div className="space-y-4">
              <p className="prose-news text-[15px]">{c.event_summary}</p>
              <div className="grid gap-4 md:grid-cols-2">
                <Block title="Reported by multiple sources" hint="Only facts that at least two different publishers report.">
                  {c.shared_facts.length ? (
                    <ul className="space-y-2 text-sm">{c.shared_facts.map((f, i) => <li key={i}>{f.statement}{cite(f.article_ids)}</li>)}</ul>
                  ) : <p className="text-sm text-muted-foreground">No facts are confirmed by more than one publisher yet.</p>}
                </Block>
                <Block title="Reported by only one source" hint="Claims a single publisher reports, with attribution.">
                  <ul className="space-y-2 text-sm">
                    {c.single_source_claims.map((s, i) => <li key={i}>{s.statement} <span className="text-muted-foreground">({s.attribution})</span>{cite([s.article_id])}</li>)}
                  </ul>
                </Block>
                <Block title="Different emphasis">
                  <ul className="space-y-2 text-sm">{c.emphasis.map((e, i) => <li key={i}><span className="font-medium">{pub[e.article_id]}:</span> {e.focus}</li>)}</ul>
                </Block>
                <Block title="Conflicting claims" hint="Where publishers state incompatible things.">
                  {c.conflicting_claims.length ? (
                    <ul className="space-y-3 text-sm">
                      {c.conflicting_claims.map((k, i) => (
                        <li key={i}><p className="font-medium">{k.topic}</p>
                          <ul className="mt-1 space-y-1 pl-3">{k.positions.map((p, j) => <li key={j}>{p.claim}{cite([p.article_id])}</li>)}</ul>
                        </li>
                      ))}
                    </ul>
                  ) : <p className="text-sm text-muted-foreground">None detected.</p>}
                </Block>
                {c.opinions.length > 0 && (
                  <Block title="Opinion & interpretation">
                    <ul className="space-y-2 text-sm">{c.opinions.map((o, i) => <li key={i}>{o.statement}{cite([o.article_id])}</li>)}</ul>
                  </Block>
                )}
                {(c.uncertainties.length > 0 || c.missing_information.length > 0) && (
                  <Block title="Uncertain or missing">
                    <ul className="list-disc space-y-1 pl-4 text-sm">
                      {[...c.uncertainties, ...c.missing_information].map((u, i) => <li key={i}>{u}</li>)}
                    </ul>
                  </Block>
                )}
              </div>
              <p className="text-xs text-muted-foreground">
                AI comparison of publisher coverage. It does not judge bias or reliability. Read the originals before drawing conclusions.
              </p>
            </div>
          )}
        </div>

        <aside className="space-y-3">
          <h2 className="headline text-xl font-semibold">Timeline</h2>
          <ol className="relative space-y-5 border-l pl-5">
            {story.timeline.map((t) => (
              <li key={t.article_id} className="relative">
                <span className="absolute top-1.5 -left-[25px] size-2.5 rounded-full border-2 border-background bg-foreground" />
                <time className="text-xs text-muted-foreground">{fullDate(t.published_at)}</time>
                <p className="text-sm font-medium"><Link href={`/article/${t.article_id}`} className="hover:underline">{t.title}</Link></p>
                <p className="flex items-center gap-1 text-xs text-muted-foreground">
                  {t.publisher}
                  <a href={t.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center hover:text-foreground" aria-label={`Original article from ${t.publisher}`}>
                    <ArrowUpRight className="size-3" />
                  </a>
                </p>
              </li>
            ))}
          </ol>
        </aside>
      </section>

      <Section title="All coverage">
        {story.articles.length ? <div className="divide-y">{story.articles.map((a) => <ArticleCard key={a.id} article={a} />)}</div> : <EmptyState title="No articles" />}
      </Section>
    </div>
  );
}
