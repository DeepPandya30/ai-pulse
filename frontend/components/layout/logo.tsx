import { Activity } from "lucide-react";
import Link from "next/link";

export function Logo() {
  return (
    <Link href="/" className="flex items-center gap-2 font-semibold" aria-label="AI Pulse home">
      <span className="grid size-7 place-items-center rounded-md bg-foreground text-background">
        <Activity className="size-4" strokeWidth={2.5} />
      </span>
      <span className="font-serif text-lg tracking-tight">
        AI <span className="text-muted-foreground">Pulse</span>
      </span>
    </Link>
  );
}
