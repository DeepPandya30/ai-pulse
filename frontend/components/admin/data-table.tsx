import type { ReactNode } from "react";

export interface Column<T> {
  key: string;
  label: string;
  render?: (row: T) => ReactNode;
  className?: string;
}

export function DataTable<T extends Record<string, unknown>>({ rows, columns, empty = "No records" }: { rows: T[] | undefined; columns: Column<T>[]; empty?: string }) {
  return (
    <div className="overflow-x-auto rounded-xl border">
      <table className="w-full text-left text-sm">
        <thead className="bg-muted/50 text-xs text-muted-foreground uppercase">
          <tr>{columns.map((c) => <th key={c.key} className="px-3 py-2 font-medium whitespace-nowrap">{c.label}</th>)}</tr>
        </thead>
        <tbody className="divide-y">
          {!rows && <tr><td className="px-3 py-6 text-center text-muted-foreground" colSpan={columns.length}>Loading…</td></tr>}
          {rows?.length === 0 && <tr><td className="px-3 py-6 text-center text-muted-foreground" colSpan={columns.length}>{empty}</td></tr>}
          {rows?.map((r, i) => (
            <tr key={(r.id as number | string) ?? i} className="align-top">
              {columns.map((c) => (
                <td key={c.key} className={c.className ?? "px-3 py-2"}>{c.render ? c.render(r) : String(r[c.key] ?? "—")}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function StatusPill({ status }: { status: string | null }) {
  const tone =
    status === "success" || status === "processed" || status === "ok" ? "bg-green-500/10 text-green-700 dark:text-green-400"
    : status === "failed" || status === "dead_letter" || status === "error" ? "bg-red-500/10 text-red-700 dark:text-red-400"
    : status === "fallback" || status === "pending" || status === "transient_error" ? "bg-amber-500/10 text-amber-700 dark:text-amber-400"
    : "bg-muted text-muted-foreground";
  return <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${tone}`}>{status ?? "—"}</span>;
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: string }) {
  return (
    <div className="rounded-xl border p-4">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}
