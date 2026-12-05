"use client";

import Link from "next/link";
import useSWR from "swr";

import { PageHeader } from "@/components/news/section";
import { ListSkeleton } from "@/components/news/states";
import type { Category } from "@/types";

export default function CategoriesPage() {
  const { data } = useSWR<Category[]>("/categories");
  return (
    <>
      <PageHeader title="Topics" description="Every item is assigned up to three AI topics automatically." />
      {!data ? <ListSkeleton rows={3} /> : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {data.map((c) => (
            <Link key={c.slug} href={`/category/${c.slug}`} className="rounded-xl border p-4 transition-colors hover:bg-muted/50">
              <p className="headline text-lg font-semibold">{c.name}</p>
              <p className="text-sm text-muted-foreground">{c.description}</p>
            </Link>
          ))}
        </div>
      )}
    </>
  );
}
