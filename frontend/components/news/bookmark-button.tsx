"use client";

import { Bookmark, BookmarkCheck } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { useAuth } from "@/hooks/use-auth";
import { ApiError } from "@/lib/api";
import { userApi } from "@/services/news";

export function BookmarkButton({ articleId, initial, onChange }: { articleId: number; initial: boolean; onChange?: (v: boolean) => void }) {
  const [saved, setSaved] = useState(initial);
  const [busy, setBusy] = useState(false);
  const { user } = useAuth();
  const router = useRouter();

  async function toggle(e: React.MouseEvent) {
    e.preventDefault();
    e.stopPropagation();
    if (!user) {
      router.push("/login?next=" + encodeURIComponent(window.location.pathname));
      return;
    }
    setBusy(true);
    const next = !saved;
    setSaved(next);
    try {
      if (next) await userApi.bookmark(articleId);
      else await userApi.unbookmark(articleId);
      onChange?.(next);
      toast.success(next ? "Saved to bookmarks" : "Removed from bookmarks");
    } catch (err) {
      setSaved(!next);
      toast.error(err instanceof ApiError ? err.message : "Could not update bookmark");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Button
      variant="ghost"
      size="icon-sm"
      onClick={toggle}
      disabled={busy}
      aria-pressed={saved}
      aria-label={saved ? "Remove bookmark" : "Bookmark article"}
      data-testid="bookmark-button"
    >
      {saved ? <BookmarkCheck className="text-foreground" /> : <Bookmark />}
    </Button>
  );
}
