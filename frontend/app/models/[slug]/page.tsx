"use client";

import { ExternalLink } from "lucide-react";
import { useParams } from "next/navigation";
import useSWR from "swr";

import { ArticleList } from "@/components/news/article-list";
import { PageHeader, Section } from "@/components/news/section";
import { ErrorState, ListSkeleton } from "@/components/news/states";
import { params as fmtParams, price } from "@/components/pulse/widgets";
import { fullDate } from "@/lib/format";
import type { AIModel } from "@/types";

export default function ModelPage() {
  const { slug } = useParams<{ slug: string }>();
  const { data: m, error } = useSWR<AIModel>(`/models/${slug}`);
  if (error) return <ErrorState error={error} />;
  if (!m) return <ListSkeleton />;
  const rows: [string, React.ReactNode][] = [
    ["Developer", m.developer],
    ["Family", m.family],
    ["Released", fullDate(m.released_at)],
    ["Type", m.model_type],
    ["Parameters", fmtParams(m.parameter_count)],
    ["Context window", m.context_window ? m.context_window.toLocaleString() + " tokens" : null],
    ["Weights", m.open_weight === true ? "Open" : m.open_weight === false ? "Closed" : null],
    ["License", m.license],
    ["Input", m.input_modalities.join(", ") || null],
    ["Output", m.output_modalities.join(", ") || null],
    ["API pricing (OpenRouter)", price(m.pricing)],
    ["Downloads (Hugging Face)", m.downloads?.toLocaleString()],
  ];
  return (
    <div className="space-y-8">
      <PageHeader title={m.name} description={`${m.developer} · registry data, not marketing claims`} />
      <dl className="grid gap-x-8 gap-y-2 rounded-xl border p-5 text-sm sm:grid-cols-2">
        {rows.filter(([, v]) => v).map(([k, v]) => (
          <div key={k} className="flex justify-between gap-4 border-b py-1 last:border-0">
            <dt className="text-muted-foreground">{k}</dt><dd className="text-right font-medium">{v}</dd>
          </div>
        ))}
      </dl>
      <div className="flex flex-wrap gap-3 text-sm">
        {m.hf_id && <a className="inline-flex items-center gap-1 underline" target="_blank" rel="noopener noreferrer" href={`https://huggingface.co/${m.hf_id}`}>Hugging Face <ExternalLink className="size-3" /></a>}
        {m.openrouter_id && <a className="inline-flex items-center gap-1 underline" target="_blank" rel="noopener noreferrer" href={`https://openrouter.ai/${m.openrouter_id}`}>OpenRouter <ExternalLink className="size-3" /></a>}
      </div>
      {m.releases && m.releases.length > 0 && (
        <Section title="Where these specs come from">
          <ul className="space-y-1 text-sm">
            {m.releases.map((r) => (
              <li key={r.source_url}>
                <span className="mr-2 rounded border px-1.5 text-[11px] uppercase text-muted-foreground">{r.spec_source}</span>
                <a href={r.source_url} target="_blank" rel="noopener noreferrer" className="underline">{r.source_name}</a>
                <span className="text-muted-foreground"> · {fullDate(r.released_at)}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}
      <Section title="Coverage">
        <ArticleList path={`/search?q=${encodeURIComponent(m.name)}`} limit={10} />
      </Section>
    </div>
  );
}
