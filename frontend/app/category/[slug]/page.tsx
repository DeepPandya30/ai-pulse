"use client";

import { useParams } from "next/navigation";
import { useState } from "react";
import useSWR from "swr";

import { ArticleList } from "@/components/news/article-list";
import { DEFAULT_FILTERS, FilterBar, filterQuery, type FilterState } from "@/components/news/filters";
import { PageHeader } from "@/components/news/section";
import { EmptyState } from "@/components/news/states";
import { qs } from "@/lib/api";
import type { Category } from "@/types";

export default function CategoryPage() {
  const { slug } = useParams<{ slug: string }>();
  const [filters, setFilters] = useState<FilterState>(DEFAULT_FILTERS);
  const { data: categories } = useSWR<Category[]>("/categories");
  const category = categories?.find((c) => c.slug === slug);
  if (categories && !category) return <EmptyState title="Category not found" />;
  return (
    <>
      <PageHeader title={category?.name ?? "…"} description={category?.description ?? undefined} />
      <FilterBar value={filters} onChange={setFilters} />
      <ArticleList path={`/categories/${slug}/articles${qs(filterQuery(filters))}`} featuredFirst />
    </>
  );
}
