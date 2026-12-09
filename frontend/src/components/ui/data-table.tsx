import { EmptyState } from "@/components/ui/states";

export type Column<T> = { key: string; header: string; cell: (row: T) => React.ReactNode; className?: string };
export function DataTable<T extends { id: string }>({ rows, columns, emptyTitle = "Aucun résultat", emptyDetail = "Aucune donnée ne correspond à cette liste." }: { rows: T[]; columns: Column<T>[]; emptyTitle?: string; emptyDetail?: string }) {
  if (!rows.length) return <EmptyState title={emptyTitle} detail={emptyDetail} />;
  return <div className="overflow-x-auto rounded-xl border border-[var(--border)]"><table className="w-full text-left text-sm"><thead className="bg-black/[.025] text-xs uppercase tracking-wide muted dark:bg-white/[.035]"><tr>{columns.map((column) => <th key={column.key} className={`px-4 py-3 font-medium ${column.className ?? ""}`}>{column.header}</th>)}</tr></thead><tbody className="divide-y divide-[var(--border)]">{rows.map((row) => <tr key={row.id} className="hover:bg-black/[.02] dark:hover:bg-white/[.025]">{columns.map((column) => <td key={column.key} className={`px-4 py-3 ${column.className ?? ""}`}>{column.cell(row)}</td>)}</tr>)}</tbody></table></div>;
}
