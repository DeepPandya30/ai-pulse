"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import { ApiError } from "@/lib/api";
import { authApi } from "@/services/news";

import { AuthCard } from "../auth-card";

function Verify() {
  const token = useSearchParams().get("token");
  const [state, setState] = useState<{ ok: boolean; message: string } | null>(null);
  const ran = useRef(false);
  useEffect(() => {
    if (ran.current) return;
    ran.current = true;
    if (!token) return;
    authApi.verify(token)
      .then(() => setState({ ok: true, message: "Your email is verified." }))
      .catch((e) => setState({ ok: false, message: e instanceof ApiError ? e.message : "Verification failed." }));
  }, [token]);
  return (
    <AuthCard title="Email verification">
      <p className="text-sm">{!token ? "This verification link is missing its token." : state?.message ?? "Verifying…"}</p>
      {(state || !token) && <Link href="/" className="text-sm underline">Go to AI Pulse</Link>}
    </AuthCard>
  );
}

export default function VerifyEmailPage() {
  return <Suspense><Verify /></Suspense>;
}
