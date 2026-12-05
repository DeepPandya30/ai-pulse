"use client";

import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { ListSkeleton } from "@/components/news/states";
import { useAuth } from "@/hooks/use-auth";

export function RequireAuth({ children, admin = false }: { children: ReactNode; admin?: boolean }) {
  const { user, loading } = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (!loading && !user) router.replace(`/login?next=${encodeURIComponent(window.location.pathname)}`);
  }, [loading, user, router]);
  if (loading || !user) return <ListSkeleton rows={3} />;
  if (admin && user.role !== "admin") {
    return <p className="rounded-xl border p-6 text-sm">You need administrator access to view this page.</p>;
  }
  return <>{children}</>;
}
