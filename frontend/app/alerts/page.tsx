"use client";

import Link from "next/link";
import { toast } from "sonner";
import useSWR from "swr";

import { RequireAuth } from "@/components/layout/require-auth";
import { PageHeader, Section } from "@/components/news/section";
import { EmptyState, ListSkeleton } from "@/components/news/states";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { api, ApiError } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Notification, Preferences } from "@/types";

const KINDS: [string, string][] = [
  ["model_release", "New model releases"],
  ["announcement", "Official lab announcements"],
  ["paper", "Important research papers"],
  ["open_source", "Major open-source releases"],
  ["funding", "Big funding & acquisitions"],
  ["followed", "Anything about what I follow"],
];
const THRESHOLDS: [number, string][] = [[60, "More"], [75, "Balanced"], [85, "Only major"]];

interface AlertSettings { alerts_enabled?: boolean; threshold?: number; kinds?: string[]; email?: boolean }

function Settings() {
  const { data: prefs, mutate } = useSWR<Preferences>("/users/preferences");
  if (!prefs) return <ListSkeleton rows={2} />;
  const ns = (prefs.notification_settings ?? {}) as AlertSettings;
  const s = { alerts_enabled: ns.alerts_enabled ?? true, threshold: ns.threshold ?? 75, kinds: ns.kinds ?? KINDS.map(([k]) => k), email: ns.email ?? false };

  async function save(patch: Partial<typeof s>) {
    try {
      const next = await api<Preferences>("/users/preferences", { method: "PATCH", json: { notification_settings: { ...ns, ...s, ...patch } } });
      mutate(next, false);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not save");
    }
  }

  return (
    <div className="space-y-5 rounded-xl border p-5 text-sm">
      <label className="flex items-center justify-between gap-4">
        <span className="font-medium">Breaking alerts</span>
        <Switch checked={s.alerts_enabled} onCheckedChange={(v) => save({ alerts_enabled: v })} aria-label="Enable alerts" />
      </label>
      <div className={cn("space-y-5", !s.alerts_enabled && "pointer-events-none opacity-50")}>
        <div className="space-y-2">
          <p className="font-medium">How many</p>
          <div className="flex gap-2">
            {THRESHOLDS.map(([v, label]) => (
              <Button key={v} size="sm" variant={s.threshold === v ? "default" : "outline"} onClick={() => save({ threshold: v })}>{label}</Button>
            ))}
          </div>
          <p className="text-xs text-muted-foreground">Alerts fire only for items scored at least {s.threshold}/100 for importance, at most 8 a day, once per story.</p>
        </div>
        <div className="space-y-2">
          <p className="font-medium">Alert me about</p>
          {KINDS.map(([k, label]) => (
            <label key={k} className="flex items-center justify-between gap-4">
              <span>{label}</span>
              <Switch
                checked={s.kinds.includes(k)}
                onCheckedChange={(v) => save({ kinds: v ? [...s.kinds, k] : s.kinds.filter((x) => x !== k) })}
                aria-label={label}
              />
            </label>
          ))}
        </div>
        <label className="flex items-center justify-between gap-4">
          <span>Also send by email</span>
          <Switch checked={s.email} onCheckedChange={(v) => save({ email: v })} aria-label="Email alerts" />
        </label>
      </div>
    </div>
  );
}

function Inbox() {
  const { data, mutate } = useSWR<{ items: Notification[] }>("/notifications");
  if (!data) return <ListSkeleton rows={3} />;
  if (!data.items.length) return <EmptyState title="No alerts yet">You&apos;ll see major AI developments here as they happen.</EmptyState>;
  return (
    <div>
      <div className="flex justify-end">
        <Button size="sm" variant="ghost" onClick={async () => { await api("/notifications/read-all", { method: "POST" }); mutate(); }}>Mark all read</Button>
      </div>
      <ul className="divide-y">
        {data.items.map((n) => (
          <li key={n.id} className={cn("py-3", !n.read_at && "font-medium")} data-testid="notification">
            <Link
              href={n.article_id ? `/article/${n.article_id}` : "#"}
              onClick={() => !n.read_at && api(`/notifications/${n.id}/read`, { method: "POST" }).then(() => mutate())}
              className="hover:underline"
            >
              {n.title}
            </Link>
            {n.body && <p className="text-sm font-normal text-muted-foreground">{n.body}</p>}
            <p className="text-xs font-normal text-muted-foreground">{timeAgo(n.created_at)} · importance {n.importance}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function AlertsPage() {
  return (
    <RequireAuth>
      <PageHeader title="Alerts" description="Breaking AI developments, filtered to what you care about." />
      <div className="grid gap-10 lg:grid-cols-[2fr_1fr]">
        <Section title="Recent alerts"><Inbox /></Section>
        <Section title="Settings"><Settings /></Section>
      </div>
    </RequireAuth>
  );
}
