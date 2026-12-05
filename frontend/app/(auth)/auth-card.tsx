import type { ReactNode } from "react";

import { Logo } from "@/components/layout/logo";

export function AuthCard({ title, description, children, footer }: { title: string; description?: string; children: ReactNode; footer?: ReactNode }) {
  return (
    <div className="w-full space-y-6 rounded-2xl border p-8 shadow-sm">
      <div className="space-y-2">
        <Logo />
        <h1 className="headline pt-2 text-2xl font-semibold">{title}</h1>
        {description && <p className="text-sm text-muted-foreground">{description}</p>}
      </div>
      {children}
      {footer && <div className="text-sm text-muted-foreground">{footer}</div>}
    </div>
  );
}
