import Link from "next/link";
import type { ReactNode } from "react";

export function Section({ title, href, children, description }: { title: string; href?: string; description?: string; children: ReactNode }) {
  return (
    <section className="space-y-2">
      <div className="flex items-end justify-between gap-4 border-b pb-2">
        <div>
          <h2 className="headline text-xl font-semibold">{title}</h2>
          {description && <p className="text-sm text-muted-foreground">{description}</p>}
        </div>
        {href && <Link href={href} className="shrink-0 text-sm text-muted-foreground hover:text-foreground hover:underline">See all →</Link>}
      </div>
      {children}
    </section>
  );
}

export function PageHeader({ title, description, children }: { title: string; description?: ReactNode; children?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="headline text-3xl font-semibold">{title}</h1>
        {description && <p className="mt-1 text-sm text-muted-foreground">{description}</p>}
      </div>
      {children}
    </div>
  );
}
