import { Clock, Layers, MessageSquare, PlayCircle, ThumbsUp } from "lucide-react";
import Link from "next/link";

import { BookmarkButton } from "@/components/news/bookmark-button";
import { AILabel, ClaimBadge, ContentTypeBadge, ImportanceBadge } from "@/components/news/labels";
import { timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { ArticleCard as Article } from "@/types";

/* eslint-disable @next/next/no-img-element -- publisher images come from arbitrary hosts */

export function ArticleCard({ article, variant = "default", onBookmarkChange }: {
  article: Article;
  variant?: "default" | "featured" | "compact";
  onBookmarkChange?: (saved: boolean) => void;
}) {
  const a = article;
  const summary = a.short_summary ?? a.description;
  const media = a.media ?? {};
  const image = a.image_url ?? (media.video_id ? `https://i.ytimg.com/vi/${media.video_id}/hqdefault.jpg` : null);
  const byline = a.content_type === "paper" && media.authors?.length
    ? `${media.authors.slice(0, 3).join(", ")}${media.authors.length > 3 ? " et al." : ""}`
    : a.source.name;
  const meta = (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
      {a.content_type && <ContentTypeBadge type={a.content_type} primary={a.is_primary_source} />}
      <span className="font-medium text-foreground">{byline}</span>
      <span aria-hidden>·</span>
      <time dateTime={a.published_at} title={a.published_at_estimated ? "Publisher gave no date; time of retrieval shown" : undefined}>
        {timeAgo(a.published_at)}{a.published_at_estimated ? "*" : ""}
      </time>
      {a.content_type !== "video" && a.content_type !== "podcast" && (
        <>
          <span aria-hidden>·</span>
          <span className="inline-flex items-center gap-1"><Clock className="size-3" />{a.reading_time_minutes} min</span>
        </>
      )}
      {a.engagement ? (
        <>
          <span aria-hidden>·</span>
          <span className="inline-flex items-center gap-1" title="Platform engagement (upvotes, points or views). Popularity is not quality.">
            <ThumbsUp className="size-3" />{Intl.NumberFormat("en", { notation: "compact" }).format(a.engagement)}
          </span>
        </>
      ) : null}
      {a.categories[0] && (
        <>
          <span aria-hidden>·</span>
          <Link href={`/category/${a.categories[0].slug}`} className="hover:text-foreground hover:underline">{a.categories[0].name}</Link>
        </>
      )}
    </div>
  );

  if (variant === "compact") {
    return (
      <article className="group flex gap-3 py-3" data-testid="article-card">
        <div className="min-w-0 flex-1">
          <Link href={`/article/${a.id}`} className="line-clamp-2 font-medium leading-snug group-hover:underline">{a.title}</Link>
          <div className="mt-1">{meta}</div>
        </div>
        <BookmarkButton articleId={a.id} initial={a.is_bookmarked} onChange={onBookmarkChange} />
      </article>
    );
  }

  const featured = variant === "featured";
  return (
    <article className={cn("group relative flex gap-4 py-5", featured && "flex-col")} data-testid="article-card">
      {image && featured && (
        <Link href={`/article/${a.id}`} className="block overflow-hidden rounded-xl bg-muted">
          <img src={image} alt="" loading="lazy" referrerPolicy="no-referrer" className="aspect-[16/9] w-full object-cover transition-transform group-hover:scale-[1.02]" />
        </Link>
      )}
      <div className="min-w-0 flex-1 space-y-2">
        {meta}
        <h3 className={cn("headline leading-snug", featured ? "text-2xl font-semibold" : "text-lg font-semibold")}>
          <Link href={`/article/${a.id}`} className="hover:underline underline-offset-4">{a.title}</Link>
        </h3>
        {summary && <p className={cn("text-sm text-muted-foreground", featured ? "line-clamp-4" : "line-clamp-3")}>{summary}</p>}
        <div className="flex flex-wrap items-center gap-3 pt-1">
          {a.ai_generated_summary && <AILabel />}
          <ClaimBadge claim={a.claim_type} />
          <ImportanceBadge score={a.importance_score} />
          {media.discussion_url && (
            <a href={media.discussion_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground hover:underline">
              <MessageSquare className="size-3" /> Discussion
            </a>
          )}
          {a.story_id && (
            <Link href={`/story/${a.story_id}`} className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground hover:underline">
              <Layers className="size-3" /> Full coverage
            </Link>
          )}
          <div className="ml-auto">
            <BookmarkButton articleId={a.id} initial={a.is_bookmarked} onChange={onBookmarkChange} />
          </div>
        </div>
        {a.reasons && a.reasons.length > 0 && (
          <p className="text-xs text-muted-foreground">Why you&apos;re seeing this: {a.reasons.join(" · ")}</p>
        )}
      </div>
      {image && !featured && (
        <Link href={`/article/${a.id}`} className="relative hidden shrink-0 self-start overflow-hidden rounded-lg bg-muted sm:block">
          <img src={image} alt="" loading="lazy" referrerPolicy="no-referrer" className="size-28 object-cover md:h-28 md:w-40" />
          {media.video_id && <PlayCircle className="absolute inset-0 m-auto size-8 text-white drop-shadow" aria-hidden />}
        </Link>
      )}
    </article>
  );
}
