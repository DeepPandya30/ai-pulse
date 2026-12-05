"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { ErrorState } from "@/components/news/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { authApi } from "@/services/news";

import { AuthCard } from "../auth-card";

function ResetForm() {
  const token = useSearchParams().get("token") ?? "";
  const [password, setPassword] = useState("");
  const [done, setDone] = useState(false);
  const [error, setError] = useState<unknown>(null);
  return (
    <AuthCard title="Choose a new password">
      {done ? (
        <p className="text-sm">Password updated. <Link href="/login" className="underline">Sign in</Link></p>
      ) : (
        <form
          className="space-y-4"
          onSubmit={async (e) => {
            e.preventDefault();
            try {
              await authApi.reset(token, password);
              setDone(true);
            } catch (err) {
              setError(err);
            }
          }}
        >
          {error ? <ErrorState error={error} /> : null}
          {!token && <ErrorState error={new Error("This reset link is missing its token.")} />}
          <div className="space-y-1">
            <Label htmlFor="password">New password</Label>
            <Input id="password" type="password" autoComplete="new-password" minLength={8} required value={password} onChange={(e) => setPassword(e.target.value)} />
          </div>
          <Button type="submit" className="w-full" disabled={!token}>Update password</Button>
        </form>
      )}
    </AuthCard>
  );
}

export default function ResetPasswordPage() {
  return <Suspense><ResetForm /></Suspense>;
}
