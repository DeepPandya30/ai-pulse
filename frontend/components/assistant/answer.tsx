import { ArrowUpRight } from "lucide-react";
import Link from "next/link";
import { Fragment, type ReactNode } from "react";

import { AILabel } from "@/components/news/labels";
import { timeAgo } from "@/lib/format";
import type { AskResponse } from "@/types";

/** Renders text with [n] citations as links to the cited source. */
function withCitations(text: string, res: AskResponse): ReactNode {
  return text.split(/(\[\d+\])/g).map((part, i) => {
    const m = part.match(/^\[(\d+)\]$/);
    const src = m ? res.sources.find((s) => s.n === Number(m[1])) : undefined;
    if (!src) return <Fragment key={i}>{part}</Fragment>;
    return (
      <Link key={i} href={`/article/${src.article_id}`} title={`${src.publisher}: ${src.title}`}
        className="mx-0.5 rounded bg-muted px-1 align-super text-[10px] font-medium hover:bg-foreground hover:text-background">
        {src.n}
      </Link>
    );
  });
}

export function AssistantAnswer({ res, onFollowUp }: { res: AskResponse; onFollowUp: (q: string) => void }) {
  const { answer } = res;
  return (
    <div className="space-y-4" data-testid="assistant-answer">
      <div className="flex items-center gap-2">
        <AILabel model={res.ai_model} fallback={res.is_fallback} />
        <span className="text-xs text-muted-foreground">Answer generated from {res.sources.length} articles in the AI Pulse database</span>
      </div>
      {answer.insufficient_information && (
        <p className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-sm">
          The collected news doesn&apos;t contain enough information to fully answer this.
        </p>
      )}
      <p className="prose-news">{withCitations(answer.summary, res)}</p>
      {answer.points.length > 0 && (
        <ul className="list-disc space-y-2 pl-5 text-[15px]">
          {answer.points.map((p, i) => <li key={i}>{withCitations(p.text, res)} {p.sources.map((s) => withCitations(`[${s}]`, res))}</li>)}
        </ul>
      )}
      {res.sources.length > 0 && (
        <div>
          <h3 className="mb-2 text-sm font-semibold">Sources</h3>
          <ol className="space-y-2">
            {res.sources.map((s) => (
              <li key={s.n} className="flex gap-2 text-sm">
                <span className="w-5 shrink-0 text-muted-foreground tabular-nums">{s.n}.</span>
                <div>
                  <Link href={`/article/${s.article_id}`} className="font-medium hover:underline">{s.title}</Link>
                  <p className="flex items-center gap-1 text-xs text-muted-foreground">
                    {s.publisher} · {timeAgo(s.published_at)}
                    <a href={s.url} target="_blank" rel="noopener noreferrer" aria-label="Original article"><ArrowUpRight className="size-3" /></a>
                  </p>
                </div>
              </li>
            ))}
          </ol>
        </div>
      )}
      {answer.follow_up_questions.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {answer.follow_up_questions.map((q) => (
            <button key={q} type="button" onClick={() => onFollowUp(q)} className="rounded-full border px-3 py-1 text-xs hover:bg-muted">{q}</button>
          ))}
        </div>
      )}
    </div>
  );
}
