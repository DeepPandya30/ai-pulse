"use client";

import { LogOut, Settings, Shield, UserRound } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { Button, buttonVariants } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useAuth } from "@/hooks/use-auth";

export function UserMenu() {
  const { user, loading, logout } = useAuth();
  const router = useRouter();
  if (loading) return <div className="h-8 w-20" />;
  if (!user) {
    return (
      <div className="flex items-center gap-1">
        <Link href="/login" className={buttonVariants({ variant: "ghost", size: "sm" })}>Sign in</Link>
        <Link href="/register" className={buttonVariants({ size: "sm", className: "hidden sm:inline-flex" })}>Create account</Link>
      </div>
    );
  }
  const initials = user.name.split(" ").map((p) => p[0]).slice(0, 2).join("").toUpperCase();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger render={<Button variant="ghost" size="icon" aria-label="Account menu" className="rounded-full" />}>
        <span className="grid size-8 place-items-center rounded-full bg-muted text-xs font-semibold">{initials}</span>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-56">
        <DropdownMenuGroup>
          <DropdownMenuLabel>
            <div className="truncate font-medium text-foreground">{user.name}</div>
            <div className="truncate text-xs">{user.email}</div>
          </DropdownMenuLabel>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={() => router.push("/profile")}><UserRound /> Profile</DropdownMenuItem>
        <DropdownMenuItem onClick={() => router.push("/profile#interests")}><Settings /> Interests</DropdownMenuItem>
        {user.role === "admin" && <DropdownMenuItem onClick={() => router.push("/admin")}><Shield /> Admin</DropdownMenuItem>}
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={async () => { await logout(); router.push("/"); }}><LogOut /> Sign out</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
