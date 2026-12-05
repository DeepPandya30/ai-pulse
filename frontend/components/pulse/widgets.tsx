"use client";

import { ExternalLink, GitFork, Star } from "lucide-react";
import Link from "next/link";

import { AILabel, ClaimBadge, ContentTypeBadge } from "@/components/news/labels";
import { timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { AIModel, Briefing, BriefingNote, Repo, TrendEntity } from "@/types";

const compact = (n: number | null | undefined) => (n == null ? "—" : Intl.NumberFormat("en", { notation: "compact" }).format(n));

export function params(n: number | null) {
  if (!n) return null;
  return n >= 1e9 ? `${(n / 1e9).toFixed(n >= 1e10 ? 0 : 1)}B params` : `${(n / 1e6).toFixed(0)}M params`;
}

export function price(p: AIModel["pricing"]) {
  const inp = Number(p?.prompt), out = Number(p?.completion);
  if (!Number.isFinite(inp) || !Number.isFinite(out)) return null;
  if (inp === 0 && out === 0) return "Free tier";
  return `$${(inp * 1e6).toFixed(2)} / $${(out * 1e6).toFixed(2)} per 1M tokens`;
}

export function ModelRow({ m }: { m: AIModel }) {
  const facts = [
    params(m.parameter_count),
    m.context_window ? `${compact(m.context_window)} context` : null,
    m.open_weight === true ? "Open weights" : m.open_weight === false ? "Closed weights" : null,
    m.license,
    price(m.pricing),
  ].filter(Boolean);
  return (
    <div className="flex items-start justify-between gap-4 py-3" data-testid="model-row">
      <div className="min-w-0">
        <Link href={`/models/${encodeURIComponent(m.slug)}`} className="font-medium hover:underline">{m.name}</Link>
        <div className="text-xs text-muted-foreground">
          <span className="font-medium text-foreground">{m.developer}</span> · {timeAgo(m.released_at)}
          {m.input_modalities.length > 1 && <> · {m.input_modalities.join(", ")}</>}
        </div>
        {facts.length > 0 && <div className="mt-1 flex flex-wrap gap-1.5">{facts.map((f) => (
          <span key={f} className="rounded border px-1.5 py-0.5 text-[11px] text-muted-foreground">{f}</span>
        ))}</div>}
      </div>
      {m.downloads ? <span className="shrink-0 text-xs text-muted-foreground" title="Hugging Face downloads">{compact(m.downloads)} dl</span> : null}
    </div>
  );
}

export function RepoRow({ r }: { r: Repo }) {
  return (
    <div className="flex items-start justify-between gap-4 py-3" data-testid="repo-row">
      <div className="min-w-0">
        <a href={r.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-medium hover:underline">
          {r.full_name} <ExternalLink className="size-3 text-muted-foreground" />
        </a>
        {r.description && <p className="line-clamp-2 text-sm text-muted-foreground">{r.description}</p>}
        <div className="mt-1 flex flex-wrap gap-2 text-[11px] text-muted-foreground">
          <span className="capitalize">{r.platform === "github" ? "GitHub" : "Hugging Face"} {r.kind !== "code" ? r.kind : ""}</span>
          {r.language && <span>{r.language}</span>}
          {r.license && <span>{r.license}</span>}
        </div>
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1"><Star className="size-3" />{compact(r.stars)}</span>
        {r.platform === "github" ? <span className="inline-flex items-center gap-1"><GitFork className="size-3" />{compact(r.forks)}</span>
          : r.downloads ? <span>{compact(r.downloads)} dl</span> : null}
      </div>
    </div>
  );
}

export function Sparkline({ values, className }: { values: number[]; className?: string }) {
  const max = Math.max(1, ...values);
  const w = 80, h = 22;
  const pts = values.map((v, i) => `${(i / Math.max(1, values.length - 1)) * w},${h - (v / max) * (h - 2) - 1}`).join(" ");
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className={cn("h-5 w-20 text-foreground", className)} aria-hidden>
      <polyline points={pts} fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
    </svg>
  );
}

export function TrendRow({ t, rank }: { t: TrendEntity; rank: number }) {
  const up = t.growth >= 1.5;
  return (
    <div className="flex items-center gap-3 py-2 text-sm" data-testid="trend-row">
      <span className="w-5 text-right text-xs text-muted-foreground">{rank}</span>
      <Link href={`/search?q=${encodeURIComponent(t.name)}`} className="min-w-0 flex-1 truncate font-medium hover:underline">{t.name}</Link>
      <span className="hidden text-[11px] text-muted-foreground sm:inline">{t.type}</span>
      <Sparkline values={t.series} />
      <span className="w-20 text-right text-xs text-muted-foreground" title={`${t.mentions} mentions from ${t.sources} sources; ${t.previous_mentions} in the previous period`}>
        {t.mentions} · <span className={cn(up && "font-medium text-emerald-600 dark:text-emerald-400")}>×{t.growth}</span>
      </span>
    </div>
  );
}

function Notes({ title, notes }: { title: string; notes: BriefingNote[] }) {
  if (!notes.length) return null;
  return (
    <div className="space-y-2">
      <h3 className="text-sm font-semibold">{title}</h3>
      <ul className="space-y-2 text-sm">
        {notes.map((n, i) => (
          <li key={i} className="leading-relaxed">
            {n.text}{" "}
            {n.refs.map((r, j) => (
              <Link key={r.n} href={`/article/${n.article_ids[j]}`} title={r.title}
                 className="ml-0.5 rounded bg-muted px-1 text-[11px] text-muted-foreground hover:text-foreground">{r.title.slice(0, 40)}{r.title.length > 40 ? "…" : ""}</Link>
            ))}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function BriefingView({ b, compactView = false }: { b: Briefing; compactView?: boolean }) {
  const sections = b.sections.filter((s) => s.items.length);
  return (
    <div className="space-y-8">
      {(b.what_matters.length > 0 || b.watch_next.length > 0) && (
        <div className="space-y-4 rounded-xl border bg-muted/40 p-5">
          <div className="flex items-center justify-between gap-2">
            <h2 className="headline text-lg font-semibold">Why it matters</h2>
            <AILabel model={b.notes_generated_by} />
          </div>
          <Notes title="What matters today" notes={b.what_matters} />
          <Notes title="What to watch next" notes={b.watch_next} />
        </div>
      )}
      {(compactView ? sections.slice(0, 1) : sections).map((s) => (
        <section key={s.key} className="space-y-2" data-testid="briefing-section">
          <h2 className="headline border-b pb-2 text-xl font-semibold">{s.title}</h2>
          <ol className="divide-y">
            {(compactView ? s.items.slice(0, 5) : s.items).map((it) => (
              <li key={it.article_id} className="space-y-1 py-3">
                <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                  <ContentTypeBadge type={it.content_type} />
                  <ClaimBadge claim={it.claim_type} />
                  <span>{timeAgo(it.published_at)}</span>
                </div>
                <Link href={`/article/${it.article_id}`} className="font-medium hover:underline">{it.title}</Link>
                {it.summary && <p className="text-sm text-muted-foreground">{it.summary}</p>}
                <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
                  <span className="text-muted-foreground">Sources:</span>
                  {it.sources.map((s) => (
                    <a key={s.url} href={s.url} target="_blank" rel="noopener noreferrer" className="text-muted-foreground underline-offset-2 hover:text-foreground hover:underline">
                      {s.name}
                    </a>
                  ))}
                </div>
              </li>
            ))}
          </ol>
        </section>
      ))}
    </div>
  );
}
