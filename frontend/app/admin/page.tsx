"use client";

import { Play, RefreshCw, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import { DataTable, Stat, StatusPill } from "@/components/admin/data-table";
import { RequireAuth } from "@/components/layout/require-auth";
import { PageHeader } from "@/components/news/section";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, ApiError } from "@/lib/api";
import { timeAgo } from "@/lib/format";

/* eslint-disable @typescript-eslint/no-explicit-any -- admin tables render loosely-typed log rows */
type Row = Record<string, any>;

async function act(fn: () => Promise<unknown>, ok: string) {
  try {
    await fn();
    toast.success(ok);
  } catch (e) {
    toast.error(e instanceof ApiError ? e.message : "Action failed");
  }
}

function Overview() {
  const { data: health } = useSWR<Row>("/admin/health", { refreshInterval: 15000 });
  const { data: analytics } = useSWR<Row>("/admin/analytics");
  const { data: usage } = useSWR<Row>("/admin/ai-usage?days=7");
  return (
    <div className="space-y-6">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Database" value={<StatusPill status={health?.database ?? null} />} />
        <Stat label="Redis / queue" value={<StatusPill status={health?.redis ?? null} />}
          hint={health?.queue_depth ? `queued: ${Object.entries(health.queue_depth).map(([k, v]) => `${k} ${v}`).join(", ")}` : undefined} />
        <Stat label="AI provider" value={<span className="text-base">{health?.llm_model ?? "…"}</span>} hint={`embeddings: ${health?.embedding_provider ?? "…"}`} />
        <Stat label="Failing sources" value={health?.failing_sources ?? "…"} />
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Articles" value={analytics?.articles ?? "…"} hint={`${analytics?.processed_articles ?? "…"} AI-processed`} />
        <Stat label="Multi-source stories" value={analytics?.stories ?? "…"} />
        <Stat label="Users" value={analytics?.users ?? "…"} hint={`${analytics?.new_users ?? 0} new in 14 days`} />
        <Stat label="Reads (14 days)" value={analytics?.reads ?? "…"} hint={`${analytics?.bookmarks ?? 0} bookmarks`} />
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="AI calls (7 days)" value={usage?.totals.calls ?? "…"} />
        <Stat label="Tokens in / out" value={<span className="text-base">{usage ? `${usage.totals.input_tokens.toLocaleString()} / ${usage.totals.output_tokens.toLocaleString()}` : "…"}</span>} />
        <Stat label="Paid AI cost" value="$0" hint="Local model; no paid API" />
        <Stat label="Errors / fallbacks" value={usage ? `${usage.totals.errors} / ${usage.totals.fallbacks}` : "…"} />
      </div>
      <div>
        <h3 className="mb-2 font-semibold">Articles by processing status</h3>
        <div className="flex flex-wrap gap-3 text-sm">
          {health && Object.entries(health.articles_by_status as Record<string, number>).map(([k, v]) => <span key={k}><StatusPill status={k} /> {v}</span>)}
        </div>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <div>
          <h3 className="mb-2 font-semibold">AI usage by day & task</h3>
          <DataTable rows={usage?.rows} columns={[
            { key: "day", label: "Day" }, { key: "task", label: "Task" }, { key: "ai_model", label: "Model" },
            { key: "calls", label: "Calls" }, { key: "cost_usd", label: "Cost", render: (r) => `$${r.cost_usd}` }, { key: "avg_ms", label: "Avg ms" },
          ]} />
        </div>
        <div>
          <h3 className="mb-2 font-semibold">Top sources (14 days)</h3>
          <DataTable rows={analytics?.top_sources} columns={[{ key: "name", label: "Source" }, { key: "count", label: "Articles" }]} />
        </div>
      </div>
    </div>
  );
}

const SOURCE_TYPES: [string, string, string][] = [
  ["rss", "RSS / Atom feed", "Feed URL"],
  ["youtube", "YouTube channel", "@handle or channel URL"],
  ["bluesky", "Bluesky profile", "name.bsky.social"],
  ["sitemap", "Sitemap (sites without RSS)", "Sitemap URL"],
];
const KINDS = ["official", "publication", "research", "researcher", "newsletter", "video", "social", "community", "podcast", "developer", "registry"];
const EMPTY = { name: "", source_type: "rss", target: "", kind: "publication", authority: 60, fetch_interval_minutes: 15, ai_filter: false };
const selectCls = "h-9 rounded-md border bg-background px-2 text-sm";

function Sources() {
  const { data, mutate } = useSWR<Row[]>("/admin/sources");
  const [form, setForm] = useState(EMPTY);
  const type = SOURCE_TYPES.find(([k]) => k === form.source_type)!;
  const byHandle = form.source_type === "youtube" || form.source_type === "bluesky";
  return (
    <div className="space-y-4">
      <form
        className="flex flex-wrap items-end gap-2 rounded-xl border p-3"
        onSubmit={(e) => {
          e.preventDefault();
          const { target, ...rest } = form;
          void act(async () => {
            await api("/admin/sources", { method: "POST", json: { ...rest, ...(byHandle ? { handle: target } : { feed_url: target }) } });
            setForm(EMPTY);
            await mutate();
          }, "Source added");
        }}
      >
        <select className={selectCls} value={form.source_type} aria-label="Source type"
          onChange={(e) => setForm({ ...form, source_type: e.target.value, kind: e.target.value === "youtube" ? "video" : e.target.value === "bluesky" ? "social" : form.kind })}>
          {SOURCE_TYPES.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
        </select>
        <Input placeholder="Name" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-44" aria-label="Source name" />
        <Input placeholder={type[2]} required type={byHandle ? "text" : "url"} value={form.target} onChange={(e) => setForm({ ...form, target: e.target.value })} className="w-64" aria-label={type[2]} />
        <select className={selectCls} value={form.kind} aria-label="Kind" onChange={(e) => setForm({ ...form, kind: e.target.value })}>
          {KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
        </select>
        <label className="flex flex-col text-[11px] text-muted-foreground">Authority
          <Input type="number" min={0} max={100} value={form.authority} onChange={(e) => setForm({ ...form, authority: Number(e.target.value) })} className="w-20" />
        </label>
        <label className="flex flex-col text-[11px] text-muted-foreground">Every (min)
          <Input type="number" min={5} max={10080} value={form.fetch_interval_minutes} onChange={(e) => setForm({ ...form, fetch_interval_minutes: Number(e.target.value) })} className="w-24" />
        </label>
        <label className="flex items-center gap-2 text-xs" title="Drop items that aren't about AI (for general-topic sources)">
          <Switch checked={form.ai_filter} onCheckedChange={(v) => setForm({ ...form, ai_filter: v })} /> AI-only filter
        </label>
        <Button type="submit">Add source</Button>
        <Button type="button" variant="outline" className="ml-auto" onClick={() => act(() => api("/admin/ingest-all", { method: "POST" }), "Ingestion queued")}>
          <RefreshCw /> Fetch all now
        </Button>
      </form>
      <DataTable rows={data} columns={[
        { key: "name", label: "Source", render: (r) => <div><p className="font-medium">{r.name}</p><p className="max-w-xs truncate text-xs text-muted-foreground">{r.feed_url}</p></div> },
        { key: "kind", label: "Kind", render: (r) => <div><p>{r.kind}</p><p className="text-xs text-muted-foreground">{r.source_type}{r.ai_filter ? " · AI filter" : ""}</p></div> },
        { key: "authority", label: "Authority" },
        { key: "fetch_interval_minutes", label: "Every", render: (r) => `${r.fetch_interval_minutes}m` },
        { key: "last_status", label: "Last fetch", render: (r) => <div><StatusPill status={r.last_status} /><p className="text-xs text-muted-foreground">{r.last_fetched_at ? timeAgo(r.last_fetched_at) : "never"}</p>{r.last_error && <p className="max-w-xs text-xs text-red-600">{r.last_error}</p>}</div> },
        { key: "is_active", label: "Enabled", render: (r) => (
          <Switch checked={r.is_active} aria-label={`Enable ${r.name}`} onCheckedChange={(v) => act(async () => { await api(`/admin/sources/${r.id}`, { method: "PATCH", json: { is_active: v } }); await mutate(); }, v ? "Enabled" : "Disabled")} />
        ) },
        { key: "actions", label: "", render: (r) => (
          <div className="flex gap-1">
            <Button size="icon-sm" variant="ghost" aria-label={`Fetch ${r.name}`} onClick={() => act(() => api(`/admin/sources/${r.id}/fetch`, { method: "POST" }), "Fetch queued")}><Play /></Button>
            <Button size="icon-sm" variant="ghost" aria-label={`Delete ${r.name}`} onClick={() => { if (confirm(`Delete ${r.name} and all its articles?`)) void act(async () => { await api(`/admin/sources/${r.id}`, { method: "DELETE" }); await mutate(); }, "Source deleted"); }}><Trash2 /></Button>
          </div>
        ) },
      ]} />
    </div>
  );
}

function Operations() {
  const { data: quotas } = useSWR<Row>("/admin/quotas", { refreshInterval: 30000 });
  const { data: failed, mutate: mutateFailed } = useSWR<Row>("/admin/failed-tasks");
  const { data: briefings, mutate: mutateBriefings } = useSWR<Row[]>("/admin/briefings");
  return (
    <div className="space-y-8">
      <section>
        <h3 className="mb-2 font-semibold">API quotas today</h3>
        <p className="mb-2 text-xs text-muted-foreground">
          All integrations use free tiers. AI runs locally ({quotas?.llm.provider}{quotas?.llm.provider === "ollama" ? `: ${quotas.llm.model}` : ""}) — no paid AI API.
        </p>
        <DataTable rows={quotas?.providers as Row[] | undefined} columns={[
          { key: "provider", label: "Provider" },
          { key: "used", label: "Used", render: (r) => r.used ?? "n/a (no Redis)" },
          { key: "limit", label: "Daily limit" },
        ]} />
      </section>
      <section className="space-y-2">
        <div className="flex items-center justify-between">
          <h3 className="font-semibold">Failed tasks</h3>
          <Button size="sm" variant="outline" onClick={() => act(async () => { await api("/admin/failed-tasks/retry", { method: "POST" }); await mutateFailed(); }, "Retry queued")}>
            <RefreshCw /> Retry all
          </Button>
        </div>
        <DataTable rows={failed?.sources as Row[] | undefined} columns={[{ key: "name", label: "Failing source" }, { key: "error", label: "Error" }]} />
        <DataTable rows={failed?.tasks as Row[] | undefined} columns={[
          { key: "task", label: "Task" }, { key: "article_id", label: "Article" },
          { key: "error", label: "Error", render: (r) => <span className="line-clamp-2 max-w-md text-xs">{r.error}</span> },
          { key: "created_at", label: "When", render: (r) => timeAgo(r.created_at) },
        ]} />
      </section>
      <section className="space-y-2">
        <div className="flex items-center justify-between">
          <h3 className="font-semibold">Daily briefings</h3>
          <div className="flex gap-2">
            {(["morning", "evening"] as const).map((ed) => (
              <Button key={ed} size="sm" variant="outline" onClick={() => act(async () => { await api(`/admin/briefings/generate?edition=${ed}`, { method: "POST" }); await mutateBriefings(); }, "Briefing generated")}>
                Generate {ed}
              </Button>
            ))}
          </div>
        </div>
        <DataTable rows={briefings} columns={[
          { key: "date", label: "Date", render: (r) => String(r.date).slice(0, 10) }, { key: "edition", label: "Edition" },
          { key: "status", label: "Status", render: (r) => <StatusPill status={r.status} /> }, { key: "items", label: "Items" },
          { key: "ai_model", label: "Notes by" }, { key: "generated_at", label: "Generated", render: (r) => timeAgo(r.generated_at) },
          { key: "error", label: "Error" },
        ]} />
      </section>
    </div>
  );
}

function LogsTable({ path, columns }: { path: string; columns: Parameters<typeof DataTable<Row>>[0]["columns"] }) {
  const { data, mutate } = useSWR<Row[]>(path, { refreshInterval: 20000 });
  return (
    <div className="space-y-2">
      <div className="flex justify-end"><Button size="sm" variant="outline" onClick={() => mutate()}><RefreshCw /> Refresh</Button></div>
      <DataTable rows={data} columns={columns} />
    </div>
  );
}

function Categories() {
  const { data, mutate } = useSWR<Row[]>("/admin/categories");
  const [form, setForm] = useState({ name: "", slug: "", description: "" });
  return (
    <div className="space-y-4">
      <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); void act(async () => { await api("/admin/categories", { method: "POST", json: form }); setForm({ name: "", slug: "", description: "" }); await mutate(); }, "Category created"); }}>
        <Input placeholder="Name" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="w-48" aria-label="Category name" />
        <Input placeholder="slug" required pattern="[a-z0-9-]+" value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value })} className="w-40" aria-label="Category slug" />
        <Input placeholder="Description" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} className="w-72" aria-label="Category description" />
        <Button type="submit">Add category</Button>
      </form>
      <p className="text-xs text-muted-foreground">The AI categorizer assigns the 16 built-in categories; custom categories can be used for curation and filtering.</p>
      <DataTable rows={data} columns={[
        { key: "name", label: "Name" }, { key: "slug", label: "Slug" }, { key: "description", label: "Description" },
        { key: "x", label: "", render: (r) => <Button size="icon-sm" variant="ghost" aria-label={`Delete ${r.name}`} onClick={() => { if (confirm(`Delete category ${r.name}?`)) void act(async () => { await api(`/admin/categories/${r.id}`, { method: "DELETE" }); await mutate(); }, "Deleted"); }}><Trash2 /></Button> },
      ]} />
    </div>
  );
}

function Users() {
  const { data, mutate } = useSWR<Row[]>("/admin/users");
  return (
    <DataTable rows={data} columns={[
      { key: "name", label: "Name" }, { key: "email", label: "Email" },
      { key: "role", label: "Role", render: (r) => (
        <select className="h-7 rounded border bg-background px-1 text-sm" value={r.role} aria-label={`Role for ${r.email}`}
          onChange={(e) => act(async () => { await api(`/admin/users/${r.id}`, { method: "PATCH", json: { role: e.target.value } }); await mutate(); }, "Role updated")}>
          <option value="user">user</option><option value="admin">admin</option>
        </select>
      ) },
      { key: "is_active", label: "Active", render: (r) => <Switch checked={r.is_active} aria-label={`Active ${r.email}`} onCheckedChange={(v) => act(async () => { await api(`/admin/users/${r.id}`, { method: "PATCH", json: { is_active: v } }); await mutate(); }, "Updated")} /> },
      { key: "email_verified", label: "Verified", render: (r) => (r.email_verified ? "yes" : "no") },
      { key: "created_at", label: "Joined", render: (r) => timeAgo(r.created_at) },
    ]} />
  );
}

export default function AdminPage() {
  return (
    <RequireAuth admin>
      <PageHeader title="Admin" description="Sources, quotas, failed tasks, briefings, AI processing, users and system health." />
      <Tabs defaultValue="overview">
        <TabsList className="flex-wrap">
          {["overview", "operations", "sources", "ingestion", "processing", "articles", "duplicates", "categories", "users", "audit"].map((t) => (
            <TabsTrigger key={t} value={t} className="capitalize">{t}</TabsTrigger>
          ))}
        </TabsList>
        <TabsContent value="overview" className="pt-4"><Overview /></TabsContent>
        <TabsContent value="operations" className="pt-4"><Operations /></TabsContent>
        <TabsContent value="sources" className="pt-4"><Sources /></TabsContent>
        <TabsContent value="ingestion" className="pt-4">
          <LogsTable path="/admin/ingestion-logs?limit=100" columns={[
            { key: "source_name", label: "Source" }, { key: "status", label: "Status", render: (r) => <StatusPill status={r.status} /> },
            { key: "started_at", label: "Started", render: (r) => timeAgo(r.started_at) },
            { key: "fetched_count", label: "Fetched" }, { key: "new_count", label: "New" }, { key: "duplicate_count", label: "Dupes" }, { key: "invalid_count", label: "Invalid" },
            { key: "error", label: "Error", className: "max-w-xs px-3 py-2 text-xs text-red-600" },
          ]} />
        </TabsContent>
        <TabsContent value="processing" className="pt-4">
          <LogsTable path="/admin/processing-logs?limit=100" columns={[
            { key: "created_at", label: "When", render: (r) => timeAgo(r.created_at) }, { key: "task", label: "Task" },
            { key: "status", label: "Status", render: (r) => <StatusPill status={r.status} /> },
            { key: "article_id", label: "Article/Story", render: (r) => r.article_id ? <a className="underline" href={`/article/${r.article_id}`}>#{r.article_id}</a> : r.story_id ? <a className="underline" href={`/story/${r.story_id}`}>story #{r.story_id}</a> : "—" },
            { key: "ai_model", label: "Model" }, { key: "prompt_version", label: "Prompt" }, { key: "processing_ms", label: "ms" },
            { key: "tokens", label: "Tokens", render: (r) => `${r.input_tokens}/${r.output_tokens}` }, { key: "cost_usd", label: "Cost", render: (r) => `$${r.cost_usd}` },
            { key: "error", label: "Error", className: "max-w-xs px-3 py-2 text-xs break-all text-red-600" },
          ]} />
        </TabsContent>
        <TabsContent value="articles" className="pt-4">
          <AdminArticles />
        </TabsContent>
        <TabsContent value="duplicates" className="pt-4">
          <LogsTable path="/admin/duplicates?limit=100" columns={[
            { key: "created_at", label: "When", render: (r) => timeAgo(r.created_at) }, { key: "reason", label: "Matched on" },
            { key: "incoming", label: "Incoming", render: (r) => <div><p className="text-xs text-muted-foreground">{r.incoming_source}</p><a className="underline" href={r.incoming_url} target="_blank" rel="noopener noreferrer">{r.incoming_title}</a></div> },
            { key: "existing", label: "Kept article", render: (r) => <a className="underline" href={`/article/${r.existing_article_id}`}>{r.existing_title}</a> },
          ]} />
        </TabsContent>
        <TabsContent value="categories" className="pt-4"><Categories /></TabsContent>
        <TabsContent value="users" className="pt-4"><Users /></TabsContent>
        <TabsContent value="audit" className="pt-4">
          <LogsTable path="/admin/audit-logs?limit=100" columns={[
            { key: "created_at", label: "When", render: (r) => timeAgo(r.created_at) }, { key: "actor", label: "Admin" }, { key: "action", label: "Action" },
            { key: "target", label: "Target", render: (r) => `${r.target_type ?? ""} ${r.target_id ?? ""}` },
            { key: "details", label: "Details", render: (r) => <code className="text-xs">{JSON.stringify(r.details)}</code> }, { key: "ip", label: "IP" },
          ]} />
        </TabsContent>
      </Tabs>
    </RequireAuth>
  );
}

function AdminArticles() {
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const { data, mutate } = useSWR<Row[]>(`/admin/articles?limit=100${status ? `&status=${status}` : ""}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  return (
    <div className="space-y-3">
      <div className="flex gap-2">
        <select className="h-8 rounded-lg border bg-background px-2 text-sm" value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status filter">
          <option value="">All statuses</option>{["pending", "processing", "processed", "failed"].map((s) => <option key={s}>{s}</option>)}
        </select>
        <Input placeholder="Filter by title" value={q} onChange={(e) => setQ(e.target.value)} className="max-w-xs" aria-label="Title filter" />
      </div>
      <DataTable rows={data} columns={[
        { key: "title", label: "Article", render: (r) => <div><a className="font-medium underline-offset-2 hover:underline" href={`/article/${r.id}`}>{r.title}</a><p className="text-xs text-muted-foreground">{r.source.name} · fetched {timeAgo(r.fetched_at)} · {r.canonical_url}</p></div> },
        { key: "processing_status", label: "Status", render: (r) => <div><StatusPill status={r.processing_status} /><p className="text-xs text-muted-foreground">attempts {r.processing_attempts}</p>{r.processing_error && <p className="max-w-xs text-xs text-red-600">{r.processing_error}</p>}</div> },
        { key: "ai_model", label: "Model" },
        { key: "story_id", label: "Story", render: (r) => r.story_id ? <a className="underline" href={`/story/${r.story_id}`}>#{r.story_id}</a> : "—" },
        { key: "x", label: "", render: (r) => <Button size="sm" variant="outline" onClick={() => act(async () => { await api(`/admin/articles/${r.id}/reprocess`, { method: "POST" }); await mutate(); }, "Re-processing queued")}>Reprocess</Button> },
      ]} />
    </div>
  );
}
