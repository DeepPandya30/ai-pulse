"use client";

import { FolderPlus, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import { RequireAuth } from "@/components/layout/require-auth";
import { ArticleList } from "@/components/news/article-list";
import { PageHeader } from "@/components/news/section";
import { EmptyState } from "@/components/news/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import { userApi } from "@/services/news";
import type { Collection } from "@/types";

function Collections() {
  const { data, mutate } = useSWR<Collection[]>("/collections");
  const [name, setName] = useState("");
  const [active, setActive] = useState<number | null>(null);
  return (
    <div className="space-y-4">
      <form
        className="flex gap-2"
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            await userApi.createCollection(name);
            setName("");
            mutate();
          } catch (err) {
            toast.error(err instanceof ApiError ? err.message : "Could not create collection");
          }
        }}
      >
        <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="New collection name" className="max-w-xs" aria-label="Collection name" />
        <Button type="submit" variant="outline" disabled={!name.trim()}><FolderPlus /> Create</Button>
      </form>
      <div className="flex flex-wrap gap-2">
        {data?.map((c) => (
          <div key={c.id} className={cn("flex items-center gap-1 rounded-full border pl-3", active === c.id && "bg-muted")}>
            <button type="button" onClick={() => setActive(c.id)} className="text-sm">{c.name} <span className="text-muted-foreground">({c.article_count})</span></button>
            <Button variant="ghost" size="icon-xs" aria-label={`Delete ${c.name}`} onClick={async () => { await userApi.deleteCollection(c.id); if (active === c.id) setActive(null); mutate(); }}>
              <Trash2 />
            </Button>
          </div>
        ))}
      </div>
      {data && data.length === 0 && <p className="text-sm text-muted-foreground">Group saved articles into collections, e.g. “Research” or “Markets”.</p>}
      {active && <ArticleList path={`/bookmarks?collection_id=${active}`} empty={<EmptyState title="This collection is empty" />} />}
    </div>
  );
}

function AddToCollectionHint() {
  return <p className="mb-2 text-xs text-muted-foreground">Tip: create a collection in the Collections tab, then add bookmarks to it from here.</p>;
}

export default function BookmarksPage() {
  const [historyKey, setHistoryKey] = useState(0);
  return (
    <RequireAuth>
      <PageHeader title="Bookmarks & history" />
      <Tabs defaultValue="saved">
        <TabsList>
          <TabsTrigger value="saved">Saved</TabsTrigger>
          <TabsTrigger value="collections">Collections</TabsTrigger>
          <TabsTrigger value="history">Reading history</TabsTrigger>
        </TabsList>
        <TabsContent value="saved" className="pt-4">
          <SavedWithCollections />
          <AddToCollectionHint />
        </TabsContent>
        <TabsContent value="collections" className="pt-4"><Collections /></TabsContent>
        <TabsContent value="history" className="pt-4">
          <div className="mb-2 flex justify-end">
            <Button variant="outline" size="sm" onClick={async () => { await userApi.clearHistory(); setHistoryKey((k) => k + 1); toast.success("History cleared"); }}>
              Clear history
            </Button>
          </div>
          <ArticleList key={historyKey} path="/history" empty={<EmptyState title="No reading history yet" />} />
        </TabsContent>
      </Tabs>
    </RequireAuth>
  );
}

function SavedWithCollections() {
  const { data: collections } = useSWR<Collection[]>("/collections");
  const [target, setTarget] = useState("");
  const [articleId, setArticleId] = useState("");
  return (
    <div className="space-y-2">
      {collections && collections.length > 0 && (
        <form
          className="flex flex-wrap items-center gap-2 text-sm"
          onSubmit={async (e) => {
            e.preventDefault();
            await userApi.bookmark(Number(articleId), Number(target));
            toast.success("Added to collection");
          }}
        >
          <span className="text-muted-foreground">Add saved article</span>
          <SavedSelect value={articleId} onChange={setArticleId} />
          <span className="text-muted-foreground">to</span>
          <select className="h-8 rounded-lg border bg-background px-2" value={target} onChange={(e) => setTarget(e.target.value)} aria-label="Collection">
            <option value="">Choose collection</option>
            {collections.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
          <Button size="sm" type="submit" disabled={!target || !articleId}>Add</Button>
        </form>
      )}
      <ArticleList path="/bookmarks" empty={<EmptyState title="No bookmarks yet">Use the bookmark icon on any article to save it here.</EmptyState>} />
    </div>
  );
}

function SavedSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const { data } = useSWR<{ items: { id: number; title: string }[] }>("/bookmarks?limit=50");
  return (
    <select className="h-8 max-w-xs rounded-lg border bg-background px-2" value={value} onChange={(e) => onChange(e.target.value)} aria-label="Saved article">
      <option value="">Choose article</option>
      {data?.items.map((a) => <option key={a.id} value={a.id}>{a.title.slice(0, 70)}</option>)}
    </select>
  );
}
