import { Layers } from "lucide-react";
import Link from "next/link";

import { ImportanceBadge } from "@/components/news/labels";
import { timeAgo } from "@/lib/format";
import type { Story } from "@/types";

export function StoryCard({ story }: { story: Story }) {
  const publishers = Array.from(new Set(story.articles.map((a) => a.source.name)));
  return (
    <article className="flex flex-col gap-3 rounded-xl border p-4 transition-colors hover:bg-muted/40" data-testid="story-card">
      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        <Layers className="size-3.5" /> {story.source_count} sources · {story.article_count} articles · updated {timeAgo(story.last_updated_at)}
        <span className="ml-auto"><ImportanceBadge score={story.importance_score} /></span>
      </div>
      <h3 className="headline text-lg leading-snug font-semibold">
        <Link href={`/story/${story.id}`} className="hover:underline underline-offset-4">{story.title}</Link>
      </h3>
      {story.summary && <p className="line-clamp-3 text-sm text-muted-foreground">{story.summary}</p>}
      <ul className="space-y-1.5 border-l pl-3">
        {story.articles.slice(0, 3).map((a) => (
          <li key={a.id} className="text-sm">
            <span className="font-medium">{a.source.name}:</span>{" "}
            <Link href={`/article/${a.id}`} className="text-muted-foreground hover:text-foreground hover:underline">{a.title}</Link>
          </li>
        ))}
      </ul>
      <Link href={`/story/${story.id}`} className="text-sm font-medium underline-offset-4 hover:underline">
        Compare coverage from {publishers.length > 1 ? publishers.slice(0, 3).join(", ") : "all sources"} →
      </Link>
    </article>
  );
}
