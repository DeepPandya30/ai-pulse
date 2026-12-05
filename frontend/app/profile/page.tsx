"use client";

import { useState } from "react";
import { toast } from "sonner";
import useSWR, { type KeyedMutator } from "swr";

import { RequireAuth } from "@/components/layout/require-auth";
import { PageHeader, Section } from "@/components/news/section";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { useAuth } from "@/hooks/use-auth";
import { ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import { authApi, userApi } from "@/services/news";
import type { Category, Preferences, User } from "@/types";

function Interests() {
  const { data: prefs, mutate } = useSWR<Preferences>("/users/preferences");
  if (!prefs) return null;
  return <InterestsForm prefs={prefs} mutate={mutate} />;
}

function InterestsForm({ prefs, mutate }: { prefs: Preferences; mutate: KeyedMutator<Preferences> }) {
  const { data: categories } = useSWR<Category[]>("/categories");
  const [selected, setSelected] = useState<string[]>(prefs.preferred_categories);

  async function save(body: Partial<Preferences> & { reset?: boolean }) {
    try {
      const next = await userApi.updatePreferences(body);
      await mutate(next, { revalidate: false });
      if (body.reset) setSelected(next.preferred_categories);
      toast.success("Preferences saved");
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Could not save");
    }
  }

  return (
    <Section title="Interests" description="Your feed ranks articles in these categories higher. You can change or reset this at any time.">
      <div id="interests" className="flex flex-wrap gap-2 pt-2">
        {categories?.map((c) => {
          const on = selected.includes(c.slug);
          return (
            <button
              key={c.slug}
              type="button"
              aria-pressed={on}
              onClick={() => setSelected((s) => (on ? s.filter((x) => x !== c.slug) : [...s, c.slug]))}
              className={cn("rounded-full border px-3 py-1.5 text-sm transition-colors", on ? "border-foreground bg-foreground text-background" : "hover:bg-muted")}
            >
              {c.name}
            </button>
          );
        })}
      </div>
      <div className="flex flex-wrap items-center gap-3 pt-4">
        <Button onClick={() => save({ preferred_categories: selected })}>Save interests</Button>
        <Button variant="outline" onClick={() => save({ reset: true })}>Reset personalization</Button>
        <label className="ml-auto flex items-center gap-2 text-sm">
          <Switch checked={prefs.personalization_enabled} onCheckedChange={(v) => save({ personalization_enabled: v })} />
          Personalized ranking
        </label>
      </div>
      <p className="text-xs text-muted-foreground">
        Reset clears selected interests and followed topics. Reading history is kept unless you clear it on the Bookmarks page.
      </p>
    </Section>
  );
}

export default function ProfilePage() {
  const { user } = useAuth();
  return (
    <RequireAuth>
      <PageHeader title="Profile" />
      <div className="space-y-10">
        {user && <Account key={user.id} user={user} />}
        <Interests />
      </div>
    </RequireAuth>
  );
}

function Account({ user }: { user: User }) {
  const { refresh } = useAuth();
  const [name, setName] = useState(user.name);
  return (
        <Section title="Account">
          <form
            className="flex max-w-md flex-col gap-3 pt-2"
            onSubmit={async (e) => {
              e.preventDefault();
              try {
                await userApi.updateProfile({ name });
                refresh();
                toast.success("Profile updated");
              } catch (err) {
                toast.error(err instanceof ApiError ? err.message : "Could not update profile");
              }
            }}
          >
            <div className="space-y-1">
              <Label htmlFor="name">Name</Label>
              <Input id="name" value={name} onChange={(e) => setName(e.target.value)} />
            </div>
            <div className="space-y-1">
              <Label>Email</Label>
              <p className="text-sm">
                {user.email}{" "}
                {user.email_verified ? <span className="text-green-600">· verified</span> : (
                  <button type="button" className="text-amber-600 underline" onClick={async () => { await authApi.resendVerification(); toast.success("Verification email sent"); }}>
                    · not verified — resend email
                  </button>
                )}
              </p>
            </div>
            <Button type="submit" className="w-fit">Save</Button>
          </form>
        </Section>
  );
}
