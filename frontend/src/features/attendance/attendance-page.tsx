"use client";

import { useDeferredValue, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { DataTable, type Column } from "@/components/ui/data-table";
import { FilterBar } from "@/components/ui/filter-bar";
import { PageHeader } from "@/components/ui/page-header";
import { Pagination } from "@/components/ui/pagination";
import { SearchInput } from "@/components/ui/search-input";
import { ErrorState, LoadingState } from "@/components/ui/states";
import { StatusBadge } from "@/components/ui/status-badge";
import { useSession } from "@/hooks/use-session";
import { domainApi } from "@/lib/domain-api";
import { ApiError } from "@/lib/api";
import { hasPermission } from "@/lib/permissions";
import { listCount, listResults, type AttendanceRecord, type MemberSearchResult } from "@/types/domain";

const err = (e: unknown) => e instanceof ApiError ? e.message : "Connexion au serveur impossible.";
const num = (v: unknown) => typeof v === "number" ? v.toLocaleString("fr-FR") : "—";

export function AttendancePage() {
  const { user } = useSession(); const site = user?.active_establishment_id ?? ""; const qc = useQueryClient();
  const [search, setSearch] = useState(""); const deferred = useDeferredValue(search); const [selected, setSelected] = useState<MemberSearchResult | null>(null); const [decision, setDecision] = useState<{ allowed: boolean; reason: string; message: string } | null>(null); const [status, setStatus] = useState(""); const [page, setPage] = useState(1); const [startDate, setStartDate] = useState(""); const [endDate, setEndDate] = useState(""); const [anomalyPage, setAnomalyPage] = useState(1);
  const canView = hasPermission(user, "view_attendance"); const canReports = hasPermission(user, "view_attendance_reports"); const canCheck = canView && hasPermission(user, "check_attendance_access");
  const dashboard = useQuery({ queryKey: ["attendance-dashboard", site], queryFn: ({ signal }) => domainApi.attendanceDashboard(site, signal), enabled: Boolean(site && canReports) });
  const anomalies = useQuery({ queryKey: ["attendance-anomalies", site, startDate, endDate, anomalyPage], queryFn: ({ signal }) => domainApi.attendanceAnomalies({ establishment_id: site, start_date: startDate || null, end_date: endDate || null, page: String(anomalyPage) }, signal), enabled: Boolean(site && canReports) });
  const members = useQuery({ queryKey: ["attendance-member-search", site, deferred], queryFn: ({ signal }) => domainApi.memberSearch(site, deferred, signal), enabled: Boolean(site && canView && deferred.trim().length >= 2) });
  const records = useQuery({ queryKey: ["attendances", site, status, page], queryFn: ({ signal }) => domainApi.attendances({ establishment_id: site, status, page }, signal), enabled: Boolean(site && canView) });
  const refresh = async () => { setDecision(null); await Promise.all([qc.invalidateQueries({ queryKey: ["attendances"] }), qc.invalidateQueries({ queryKey: ["attendance-dashboard"] }), qc.invalidateQueries({ queryKey: ["attendance-member-search"] })]); };
  const check = useMutation({ mutationFn: () => domainApi.checkAccess({ establishment_id: site, client_id: selected!.id, method: "MANUAL" }), onSuccess: (r) => setDecision(r), onError: (e) => { if (e instanceof ApiError && e.payload && typeof e.payload === "object" && "allowed" in e.payload) setDecision(e.payload as { allowed: boolean; reason: string; message: string }); else toast.error(err(e)); } });
  const enter = useMutation({ mutationFn: () => domainApi.enterAttendance({ establishment_id: site, client_id: selected!.id, method: "MANUAL", idempotency_key: crypto.randomUUID() }), onSuccess: async (r) => { setDecision(r); if (r.allowed) toast.success("Entrée enregistrée."); await refresh(); }, onError: async (e) => { if (e instanceof ApiError && e.payload && typeof e.payload === "object" && "allowed" in e.payload) { const r = e.payload as { allowed: boolean; reason: string; message: string }; setDecision(r); } else toast.error(err(e)); await refresh(); } });
  const exit = useMutation({ mutationFn: () => domainApi.exitAttendance({ establishment_id: site, client_id: selected!.id }), onSuccess: async () => { toast.success("Sortie enregistrée."); await refresh(); }, onError: (e) => toast.error(err(e)) });
  const cols: Column<AttendanceRecord>[] = [
    { key: "client", header: "Client", cell: (a) => <span>{a.client_first_name} {a.client_last_name}<span className="ml-2 text-xs muted">{a.client_code}</span></span> },
    { key: "entry", header: "Entrée", cell: (a) => new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short" }).format(new Date(a.checked_in_at)) },
    { key: "exit", header: "Sortie", cell: (a) => a.checked_out_at ? new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short" }).format(new Date(a.checked_out_at)) : "—" },
    { key: "site", header: "Établissement", cell: (a) => a.establishment_name },
    { key: "method", header: "Pointage", cell: (a) => a.entry_method },
    { key: "status", header: "Statut", cell: (a) => <StatusBadge status={a.status === "PRESENT" ? "active" : a.status === "COMPLETED" ? "inactive" : "expired"} label={a.status} /> },
  ];
  const anomalyCols: Column<{ attendance: AttendanceRecord; reason: string; max_presence_minutes: number; elapsed_seconds: number }>[] = [
    { key: "client", header: "Client", cell: (row) => `${row.attendance.client_first_name} ${row.attendance.client_last_name}` },
    { key: "entry", header: "Entrée", cell: (row) => new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short" }).format(new Date(row.attendance.checked_in_at)) },
    { key: "reason", header: "Motif", cell: (row) => row.reason === "EXIT_NOT_RECORDED" ? "Sortie non enregistrée" : "Durée de présence dépassée" },
    { key: "elapsed", header: "Durée", cell: (row) => `${Math.floor(row.elapsed_seconds / 3600)} h ${Math.floor((row.elapsed_seconds % 3600) / 60)} min` },
  ];
  const anomalyRows = listResults(anomalies.data).map((row) => ({ ...row, id: row.attendance.id }));
  return <><PageHeader title="Présences" description="Recherche de membre et contrôle d’accès évalués par le backend." />
    {!site ? <ErrorState title="Aucun établissement actif" detail="Sélectionnez un établissement." /> : <>
      {canReports && (dashboard.isLoading ? <LoadingState label="Chargement des indicateurs…" /> : dashboard.isError ? <ErrorState title="Indicateurs indisponibles" detail={err(dashboard.error)} /> : dashboard.data && <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{[["Présents", num(dashboard.data.currently_present)], ["Entrées aujourd’hui", num(dashboard.data.entries_today)], ["Visites aujourd’hui", num(dashboard.data.visits_today)], ["Accès refusés", num(dashboard.data.denied_access_today)]].map(([label, value]) => <div className="panel p-4" key={label}><p className="text-sm muted">{label}</p><p className="mt-2 text-2xl font-semibold">{value}</p></div>)}</div>)}
      {canReports && <section className="panel mb-5 p-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div><h2 className="font-semibold">Anomalies de présence</h2><p className="text-sm muted">Détection et période calculées par le backend.</p></div>
          <div className="flex flex-wrap gap-3">
            <label className="text-sm">Du<input aria-label="Début de période des anomalies" type="date" className="ml-2 h-10 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={startDate} onChange={(e) => { setStartDate(e.target.value); setAnomalyPage(1); }} /></label>
            <label className="text-sm">Au<input aria-label="Fin de période des anomalies" type="date" className="ml-2 h-10 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={endDate} onChange={(e) => { setEndDate(e.target.value); setAnomalyPage(1); }} /></label>
          </div>
        </div>
        {anomalies.isLoading ? <LoadingState label="Chargement des anomalies…" /> : anomalies.isError ? <ErrorState title="Anomalies indisponibles" detail={err(anomalies.error)} /> : <div className="mt-3">
          <DataTable rows={anomalyRows} columns={anomalyCols} emptyTitle="Aucune anomalie" emptyDetail="Aucune anomalie ne correspond à cette période." />
          {listCount(anomalies.data) > 25 && <div className="mt-3"><Pagination page={anomalyPage} pageCount={Math.ceil(listCount(anomalies.data) / 25)} onPageChange={setAnomalyPage} /></div>}
        </div>}
      </section>}
      {canCheck && <section className="panel mb-6 p-5"><h2 className="font-semibold">Pointage à l’accueil</h2><p className="mt-1 text-sm muted">Recherchez par nom, code ou téléphone. Les résultats et la décision d’accès proviennent du serveur.</p><div className="mt-3 max-w-xl"><SearchInput label="Rechercher un membre" placeholder="Nom, code ou téléphone" value={search} onChange={(v) => { setSearch(v); setSelected(null); setDecision(null); }} /></div>
        {deferred.trim().length >= 2 && (members.isLoading ? <p className="mt-3 text-sm muted">Recherche…</p> : members.isError ? <p role="alert" className="mt-3 text-sm text-red-600">{err(members.error)}</p> : <div className="mt-3 flex flex-wrap gap-2">{(members.data ?? []).map((m) => <button key={m.id} onClick={() => { setSelected(m); setDecision(null); }} className={`rounded-xl border p-3 text-left text-sm ${selected?.id === m.id ? "border-orange-500 bg-orange-50 dark:bg-orange-950/30" : "border-[var(--border)]"}`}><span className="block font-medium">{m.first_name} {m.last_name} · {m.code}</span><span className="text-xs muted">Abonnement : {m.subscription_status ?? "aucun"}{m.subscription_end_date ? ` · fin ${m.subscription_end_date}` : ""}</span></button>)}</div>)}
        {selected && <div className="mt-4 rounded-xl border border-[var(--border)] p-4"><div className="flex flex-wrap items-center justify-between gap-3"><div><p className="font-medium">{selected.first_name} {selected.last_name}</p><p className="text-sm muted">{selected.access_message}</p></div><div className="flex gap-2">{hasPermission(user, "check_attendance_access") && <Button variant="outline" onClick={() => { setDecision(null); check.mutate(); }} disabled={check.isPending}>{check.isPending ? "Vérification…" : "Vérifier l’accès"}</Button>}{selected.currently_present ? hasPermission(user, "register_attendance_exit") && <Button onClick={() => exit.mutate()} disabled={exit.isPending}>{exit.isPending ? "Enregistrement…" : "Enregistrer la sortie"}</Button> : hasPermission(user, "register_attendance_entry") && <Button onClick={() => enter.mutate()} disabled={!decision?.allowed || enter.isPending}>{enter.isPending ? "Pointage…" : "Enregistrer l’entrée"}</Button>}</div></div>{decision && <p role="status" className={`mt-3 rounded-lg p-3 text-sm ${decision.allowed ? "bg-emerald-50 text-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-300" : "bg-red-50 text-red-800 dark:bg-red-950/30 dark:text-red-300"}`}>{decision.allowed ? "Accès autorisé" : "Accès refusé"} · {decision.message} <span className="text-xs">({decision.reason})</span></p>}{enter.isError && <p role="alert" className="mt-2 text-sm text-red-600">{err(enter.error)}</p>}</div>}
      </section>}
      {canView && <><div className="panel mb-4 p-4"><FilterBar><label className="text-sm">Historique<select aria-label="Filtrer le statut de présence" className="ml-2 h-10 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}><option value="">Tous</option><option value="PRESENT">Présent</option><option value="COMPLETED">Terminé</option><option value="CANCELLED">Annulé</option></select></label></FilterBar></div>{records.isLoading ? <LoadingState label="Chargement des présences…" /> : records.isError ? <ErrorState title="Impossible de charger l’historique" detail={err(records.error)} /> : <><DataTable rows={listResults(records.data)} columns={cols} emptyTitle="Aucune présence" emptyDetail="Aucun pointage ne correspond au filtre." />{listCount(records.data) > 25 && <div className="mt-3"><Pagination page={page} pageCount={Math.ceil(listCount(records.data) / 25)} onPageChange={setPage} /></div>}</>}</>}
      {!canView && <ErrorState title="Accès non autorisé" detail="Votre compte ne dispose pas de la permission de consultation des présences nécessaire." />}
    </>}
  </>;
}
