"use client";

import Link from "next/link";
import { useState } from "react";

import { ErrorState } from "@/components/news/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { authApi } from "@/services/news";

import { AuthCard } from "../auth-card";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  return (
    <AuthCard title="Reset your password" footer={<Link href="/login" className="underline">Back to sign in</Link>}>
      {sent ? <p className="text-sm">{sent}</p> : (
        <form
          className="space-y-4"
          onSubmit={async (e) => {
            e.preventDefault();
            try {
              setSent((await authApi.forgot(email)).message);
            } catch (err) {
              setError(err);
            }
          }}
        >
          {error ? <ErrorState error={error} /> : null}
          <div className="space-y-1">
            <Label htmlFor="email">Email</Label>
            <Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <Button type="submit" className="w-full">Send reset link</Button>
        </form>
      )}
    </AuthCard>
  );
}
