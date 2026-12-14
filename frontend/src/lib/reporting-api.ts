import { request } from "@/lib/api";

export type ReportRecord = Record<string, unknown>;
export type ReportPeriod = { start: string; end: string };
const query = (values: Record<string, string | undefined>) => {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) if (value) params.set(key, value);
  return params.size ? `?${params.toString()}` : "";
};

export function periodBounds(preset: string, startInput = "", endInput = "", now = new Date()): ReportPeriod {
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const iso = (date: Date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  let start = today;
  if (preset === "this_week") start = new Date(today.getFullYear(), today.getMonth(), today.getDate() - ((today.getDay() + 6) % 7));
  else if (preset === "this_month") start = new Date(today.getFullYear(), today.getMonth(), 1);
  else if (preset === "this_quarter") start = new Date(today.getFullYear(), Math.floor(today.getMonth() / 3) * 3, 1);
  else if (preset === "this_year") start = new Date(today.getFullYear(), 0, 1);
  else if (preset === "custom") {
    if (!startInput || !endInput || startInput > endInput) return { start: "", end: "" };
    return { start: startInput, end: endInput };
  }
  return { start: iso(start), end: iso(today) };
}

export function previousPeriod(period: ReportPeriod): ReportPeriod {
  if (!period.start || !period.end) return { start: "", end: "" };
  const start = new Date(`${period.start}T00:00:00`);
  const end = new Date(`${period.end}T00:00:00`);
  const length = Math.floor((end.getTime() - start.getTime()) / 86_400_000) + 1;
  const previousEnd = new Date(start.getFullYear(), start.getMonth(), start.getDate() - 1);
  const previousStart = new Date(previousEnd.getFullYear(), previousEnd.getMonth(), previousEnd.getDate() - length + 1);
  const iso = (date: Date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  return { start: iso(previousStart), end: iso(previousEnd) };
}

export function records(value: unknown): ReportRecord[] {
  return Array.isArray(value) ? value.filter((row): row is ReportRecord => Boolean(row && typeof row === "object")) : [];
}

export function reportCsv(rows: Array<Record<string, string | number | null | undefined>>) {
  if (!rows.length) return "";
  const columns = [...new Set(rows.flatMap((row) => Object.keys(row)))];
  const safe = (value: unknown) => {
    let text = String(value ?? "");
    if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
    return `"${text.replaceAll('"', '""')}"`;
  };
  return `\uFEFF${[columns, ...rows.map((row) => columns.map((column) => row[column] ?? ""))].map((line) => line.map(safe).join(",")).join("\r\n")}`;
}

export const reportingApi = {
  financialDashboard: (establishmentId: string, period: ReportPeriod, signal?: AbortSignal) => request<ReportRecord>(`/api/financial-reports/dashboard/${query({ establishment_id: establishmentId, period: "custom", start: period.start, end: period.end })}`, { signal }),
  financialPayments: (establishmentId: string, period: ReportPeriod, signal?: AbortSignal) => request<{ results: ReportRecord[] }>(`/api/financial-reports/payments/${query({ establishment_id: establishmentId, period: "custom", start: period.start, end: period.end })}`, { signal }),
  financialExpenses: (establishmentId: string, period: ReportPeriod, signal?: AbortSignal) => request<{ results: ReportRecord[] }>(`/api/financial-reports/expenses/${query({ establishment_id: establishmentId, period: "custom", start: period.start, end: period.end })}`, { signal }),
  financialCash: (establishmentId: string, period: ReportPeriod, signal?: AbortSignal) => request<ReportRecord[]>(`/api/financial-reports/cash/${query({ establishment_id: establishmentId, period: "custom", start: period.start, end: period.end })}`, { signal }),
  subscriptionStatistics: (establishmentId: string, period: ReportPeriod, signal?: AbortSignal) => request<ReportRecord>(`/api/subscriptions/statistics/${query({ establishment_id: establishmentId, from: period.start, to: period.end })}`, { signal }),
  attendanceDashboard: (establishmentId: string, signal?: AbortSignal) => request<ReportRecord>(`/api/attendance/dashboard/${query({ establishment_id: establishmentId })}`, { signal }),
  attendanceReport: (establishmentId: string, period: ReportPeriod, signal?: AbortSignal) => request<ReportRecord>(`/api/attendance/reports/${query({ establishment_id: establishmentId, start_date: period.start, end_date: period.end })}`, { signal }),
  attendancePeakHours: (establishmentId: string, period: ReportPeriod, signal?: AbortSignal) => request<ReportRecord[]>(`/api/attendance/peak-hours/${query({ establishment_id: establishmentId, start_date: period.start, end_date: period.end })}`, { signal }),
  trainingReports: (establishmentId: string, period: ReportPeriod, signal?: AbortSignal) => request<ReportRecord>(`/api/training/reports/${query({ establishment_id: establishmentId, start_date: period.start, end_date: period.end })}`, { signal }),
};
