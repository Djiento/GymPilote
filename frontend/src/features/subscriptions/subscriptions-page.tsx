"use client";

import { useDeferredValue, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { DataTable, type Column } from "@/components/ui/data-table";
import { FilterBar } from "@/components/ui/filter-bar";
import { FormDialog } from "@/components/ui/form-dialog";
import { PageHeader } from "@/components/ui/page-header";
import { Pagination } from "@/components/ui/pagination";
import { SearchInput } from "@/components/ui/search-input";
import { ErrorState, LoadingState } from "@/components/ui/states";
import { StatusBadge } from "@/components/ui/status-badge";
import { useSession } from "@/hooks/use-session";
import { domainApi } from "@/lib/domain-api";
import { ApiError } from "@/lib/api";
import { hasPermission } from "@/lib/permissions";
import { listCount, listResults, type SubscriptionRecord } from "@/types/domain";

const labels: Record<SubscriptionRecord["status"], string> = { PENDING_PAYMENT: "En attente", SCHEDULED: "Planifié", ACTIVE: "Actif", PAUSED: "En pause", SUSPENDED: "Suspendu", EXPIRED: "Expiré", CANCELLED: "Annulé" };
const statusColor: Record<SubscriptionRecord["status"], string> = { PENDING_PAYMENT: "pending", SCHEDULED: "pending", ACTIVE: "active", PAUSED: "inactive", SUSPENDED: "expired", EXPIRED: "expired", CANCELLED: "inactive" };
const err = (e: unknown) => e instanceof ApiError ? e.message : "Connexion au serveur impossible.";
const input = "h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm";

export function SubscriptionsPage({ initialClientId = "" }: { initialClientId?: string }) {
  const { user } = useSession(); const site = user?.active_establishment_id ?? ""; const qc = useQueryClient();
  const [search, setSearch] = useState(""); const deferred = useDeferredValue(search); const [status, setStatus] = useState(""); const [page, setPage] = useState(1); const [open, setOpen] = useState(Boolean(initialClientId));
  const [clientSearch, setClientSearch] = useState(""); const [clientId, setClientId] = useState(initialClientId); const [planId, setPlanId] = useState(""); const [startDate, setStartDate] = useState(""); const [discount, setDiscount] = useState(""); const [discountReason, setDiscountReason] = useState("");
  const preselectedClient = useQuery({ queryKey: ["client", initialClientId], queryFn: ({ signal }) => domainApi.client(initialClientId, signal), enabled: Boolean(initialClientId) });
  const list = useQuery({ queryKey: ["subscriptions", site, deferred, status, page], queryFn: ({ signal }) => domainApi.subscriptions({ establishment_id: site, search: deferred, status, page }, signal), enabled: Boolean(site) });
  const plansQuery = useQuery({ queryKey: ["subscription-plans", site], queryFn: ({ signal }) => domainApi.subscriptionPlans(signal), enabled: open });
  const clientsQuery = useQuery({ queryKey: ["subscription-client-search", site, clientSearch], queryFn: ({ signal }) => domainApi.clients({ establishment_id: site, search: clientSearch, status: "ACTIVE", page_size: 10 }, signal), enabled: open && clientSearch.length >= 2 });
  const create = useMutation({ mutationFn: domainApi.createSubscription, onSuccess: async (record) => { await qc.invalidateQueries({ queryKey: ["subscriptions"] }); setOpen(false); toast.success(`Abonnement ${record.number} enregistré.`); setClientId(""); setPlanId(""); }, onError: (e) => toast.error(err(e)) });
  const rows = listResults(list.data);
  const cols: Column<SubscriptionRecord>[] = [
    { key: "number", header: "Référence", cell: (s) => <span className="font-medium">{s.number}</span> },
    { key: "client", header: "Client", cell: (s) => s.client_name },
    { key: "plan", header: "Formule", cell: (s) => s.plan_name_snapshot },
    { key: "period", header: "Période", cell: (s) => <span className="text-xs">{s.start_date} → {s.end_date}</span> },
    { key: "amount", header: "Montant dû", cell: (s) => `${s.amount_due} ${s.currency}` },
    { key: "site", header: "Établissement", cell: (s) => s.establishment_name },
    { key: "status", header: "Statut", cell: (s) => <StatusBadge status={statusColor[s.status]} label={labels[s.status]} /> },
    { key: "actions", header: "Actions", cell: (s) => <SubscriptionActions subscription={s} /> },
  ];
  return <><PageHeader title="Abonnements" description="Formules et abonnements gérés par le serveur." >{hasPermission(user, "add_subscription") && <Button onClick={() => setOpen(true)}>Nouvel abonnement</Button>}</PageHeader>
    <div className="panel mb-5 p-4"><FilterBar><SearchInput label="Rechercher un abonnement" placeholder="Client, référence ou formule" value={search} onChange={(value) => { setSearch(value); setPage(1); }} /><select className={input} aria-label="Filtrer par statut" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}><option value="">Tous les statuts</option>{Object.entries(labels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></FilterBar></div>
    {!site ? <ErrorState title="Aucun établissement actif" detail="Sélectionnez un établissement." /> : list.isLoading ? <LoadingState label="Chargement des abonnements…" /> : list.isError ? <ErrorState title="Impossible de charger les abonnements" detail={err(list.error)} action={<Button variant="outline" onClick={() => list.refetch()}>Réessayer</Button>} /> : <><DataTable rows={rows} columns={cols} emptyTitle="Aucun abonnement" emptyDetail="Les résultats apparaîtront ici après leur création." />{listCount(list.data) > 25 && <div className="mt-3"><Pagination page={page} pageCount={Math.ceil(listCount(list.data) / 25)} onPageChange={setPage} /></div>}</>}
    <FormDialog open={open} title="Créer un abonnement" onClose={() => setOpen(false)}><form className="space-y-4" onSubmit={(e) => { e.preventDefault(); create.mutate({ client_id: clientId, plan_id: planId, establishment_id: site, ...(startDate ? { start_date: startDate } : {}), ...(discount ? { discount_amount: discount, discount_reason: discountReason } : {}) }); }}>
      <label className="block text-sm">Rechercher un client<input className={`${input} mt-1`} value={clientSearch} onChange={(e) => { setClientSearch(e.target.value); setClientId(""); }} placeholder="Deux caractères minimum" /></label>{clientId && <p className="text-sm">Client sélectionné : {preselectedClient.data ? `${preselectedClient.data.first_name} ${preselectedClient.data.last_name} · ${preselectedClient.data.code}` : "Chargement du dossier…"}</p>}
      {clientsQuery.isLoading && <p className="text-xs muted">Recherche…</p>}{listResults(clientsQuery.data).map((c) => <button type="button" key={c.id} onClick={() => setClientId(c.id)} className={`mr-2 rounded-lg border px-3 py-2 text-sm ${clientId === c.id ? "border-orange-500 bg-orange-50" : "border-[var(--border)]"}`}>{c.first_name} {c.last_name} · {c.code}</button>)}
      <label className="block text-sm">Formule<select required className={`${input} mt-1`} value={planId} onChange={(e) => setPlanId(e.target.value)}><option value="">Sélectionner…</option>{listResults(plansQuery.data).filter((p) => p.is_active).map((p) => <option key={p.id} value={p.id}>{p.name} · {p.duration_value} {p.duration_unit.toLowerCase()}</option>)}</select></label>
      {planId && <PlanPriceNotice id={planId} site={site} />}
      <label className="block text-sm">Date de début (facultative)<input className={`${input} mt-1`} type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} /></label>
      <label className="block text-sm">Remise autorisée<input className={`${input} mt-1`} inputMode="decimal" value={discount} onChange={(e) => setDiscount(e.target.value)} placeholder="0" /></label>{discount && Number(discount) > 0 && <label className="block text-sm">Motif de remise<input required className={`${input} mt-1`} value={discountReason} onChange={(e) => setDiscountReason(e.target.value)} /></label>}
      {create.isError && <p role="alert" className="text-sm text-red-600">{err(create.error)}</p>}
      <div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={() => setOpen(false)}>Annuler</Button><Button type="submit" disabled={!clientId || !planId || create.isPending || (Number(discount) > 0 && !discountReason.trim())}>{create.isPending ? "Enregistrement…" : "Créer"}</Button></div>
      <p className="text-xs muted">Le backend détermine le tarif, les dates et l’état financier. La création n’active pas automatiquement un abonnement non réglé.</p>
    </form></FormDialog>
  </>;
}
function PlanPriceNotice({ id, site }: { id: string; site: string }) { const q = useQuery({ queryKey: ["plan-prices", id], queryFn: ({ signal }) => domainApi.planPrices(id, signal) }); const price = q.data?.find((p) => p.establishment_id === site && p.is_active); return <p className="text-xs muted">{q.isLoading ? "Chargement du tarif…" : q.isError ? "Tarif indisponible; le backend validera la formule." : price ? `Tarif configuré : ${price.amount} ${price.currency} (le serveur appliquera le tarif valide).` : "Aucun tarif actif retourné pour cet établissement."}</p>; }

function SubscriptionActions({ subscription }: { subscription: SubscriptionRecord }) {
  const { user } = useSession(); const qc = useQueryClient(); const [action, setAction] = useState(""); const [reason, setReason] = useState(""); const [planId, setPlanId] = useState(""); const [date, setDate] = useState("");
  const plans = useQuery({ queryKey: ["subscription-plans", "actions"], queryFn: ({ signal }) => domainApi.subscriptionPlans(signal), enabled: action === "renew" || action === "change-plan" });
  const history = useQuery({ queryKey: ["subscription-history", subscription.id], queryFn: ({ signal }) => domainApi.subscriptionHistory(subscription.id, signal), enabled: action === "history" });
  const mutation = useMutation({ mutationFn: () => {
    const body = action === "renew" ? { plan_id: planId, establishment_id: subscription.establishment_id, ...(date ? { start_date: date } : {}) } : action === "change-plan" ? { plan_id: planId, establishment_id: subscription.establishment_id, reason, ...(date ? { effective_date: date } : {}) } : action === "pause" ? { reason, ...(date ? { planned_resume_date: date } : {}) } : action === "resume" ? {} : { reason };
    return domainApi.subscriptionAction(subscription.id, action, body);
  }, onSuccess: async () => { await qc.invalidateQueries({ queryKey: ["subscriptions"] }); setAction(""); setReason(""); toast.success("Action appliquée par le backend."); }, onError: (e) => toast.error(err(e)) });
  const allowed = [
    ...(subscription.status === "PENDING_PAYMENT" && hasPermission(user, "activate_subscription") ? [["activate", "Activer"]] : []),
    ...(hasPermission(user, "renew_subscription") && ["ACTIVE", "EXPIRED", "PAUSED"].includes(subscription.status) ? [["renew", "Renouveler"]] : []),
    ...(subscription.status === "ACTIVE" && hasPermission(user, "pause_subscription") ? [["pause", "Suspendre temporairement"]] : []),
    ...(subscription.status === "PAUSED" && hasPermission(user, "resume_subscription") ? [["resume", "Reprendre"]] : []),
    ...(subscription.status === "ACTIVE" && hasPermission(user, "suspend_subscription") ? [["suspend", "Suspendre"]] : []),
    ...(subscription.status === "SUSPENDED" && hasPermission(user, "reactivate_subscription") ? [["reactivate", "Réactiver"]] : []),
    ...(["ACTIVE", "SCHEDULED"].includes(subscription.status) && hasPermission(user, "change_subscription_plan") ? [["change-plan", "Changer la formule"]] : []),
    ...(["ACTIVE", "PENDING_PAYMENT", "SCHEDULED", "PAUSED", "SUSPENDED"].includes(subscription.status) && hasPermission(user, "cancel_subscription") ? [["cancel", "Annuler"]] : []),
    ...(hasPermission(user, "view_subscription_history") ? [["history", "Historique"]] : []),
  ];
  if (!allowed.length) return <span className="text-xs muted">—</span>;
  return <><div className="flex flex-wrap gap-1">{allowed.map(([code, label]) => <button key={code} className="rounded-lg border border-[var(--border)] px-2 py-1 text-xs" onClick={() => setAction(code)}>{label}</button>)}</div>{action === "history" && <FormDialog open title={`Historique · ${subscription.number}`} onClose={() => setAction("")}>{history.isLoading ? <LoadingState label="Chargement de l’historique…" /> : history.isError ? <ErrorState title="Historique indisponible" detail={err(history.error)} /> : <div className="max-h-[60vh] space-y-3 overflow-y-auto">{(history.data ?? []).map((event) => <article className="rounded-xl border border-[var(--border)] p-3" key={event.id}><p className="font-medium">{event.event_type}</p><p className="mt-1 text-xs muted">{event.actor_name ?? "Système"} · {new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium", timeStyle: "short" }).format(new Date(event.occurred_at))}</p>{event.reason && <p className="mt-2 text-sm">{event.reason}</p>}</article>)}</div>}</FormDialog>}{Boolean(action && action !== "history") && <FormDialog open title={allowed.find(([code]) => code === action)?.[1] ?? "Action abonnement"} onClose={() => setAction("")}><form className="space-y-3" onSubmit={(e) => { e.preventDefault(); mutation.mutate(); }}>
    {(action === "renew" || action === "change-plan") && <label className="block text-sm">Nouvelle formule<select required className={`${input} mt-1`} value={planId} onChange={(e) => setPlanId(e.target.value)}><option value="">Sélectionner…</option>{listResults(plans.data).filter((p) => p.is_active).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>}
    {action !== "resume" && <label className="block text-sm">Motif{action === "pause" ? " (requis)" : " (requis)"}<textarea required className={`${input} mt-1 min-h-20 py-2`} value={reason} onChange={(e) => setReason(e.target.value)} /></label>}
    {(action === "pause" || action === "renew" || action === "change-plan") && <label className="block text-sm">{action === "pause" ? "Date prévue de reprise" : action === "change-plan" ? "Date d’effet (facultative)" : "Date de début (facultative)"}<input type="date" className={`${input} mt-1`} value={date} onChange={(e) => setDate(e.target.value)} /></label>}
    {mutation.isError && <p role="alert" className="text-sm text-red-600">{err(mutation.error)}</p>}<div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={() => setAction("")}>Retour</Button><Button type="submit" disabled={mutation.isPending || (action === "renew" && !planId)}>{mutation.isPending ? "Traitement…" : "Confirmer"}</Button></div>
    </form></FormDialog>}</>;
}
