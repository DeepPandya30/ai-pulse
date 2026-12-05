"use client";

import useSWRInfinite from "swr/infinite";

import { fetcher } from "@/lib/api";
import type { Page } from "@/types";

/** Offset-paginated list with "load more". `path` must not contain limit/offset; pass null to pause. */
export function usePaged<T>(path: string | null, limit = 20) {
  const sep = path?.includes("?") ? "&" : "?";
  const { data, error, isLoading, size, setSize, mutate, isValidating } = useSWRInfinite<Page<T>>(
    (index, prev) => {
      if (!path) return null;
      if (prev && !prev.has_more) return null;
      return `${path}${sep}limit=${limit}&offset=${index * limit}`;
    },
    fetcher,
    { revalidateFirstPage: false },
  );
  const items = data ? data.flatMap((p) => p.items) : [];
  const hasMore = data ? data[data.length - 1]?.has_more : false;
  return {
    items,
    error,
    isLoading,
    isLoadingMore: isValidating && size > (data?.length ?? 0),
    hasMore,
    loadMore: () => setSize(size + 1),
    mutate,
  };
}
