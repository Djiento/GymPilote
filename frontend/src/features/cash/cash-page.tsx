"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { DataTable, type Column } from "@/components/ui/data-table";
import { FormDialog } from "@/components/ui/form-dialog";
import { PageHeader } from "@/components/ui/page-header";
import { ErrorState, LoadingState } from "@/components/ui/states";
import { useSession } from "@/hooks/use-session";
import { domainApi } from "@/lib/domain-api";
import { ApiError } from "@/lib/api";
import { hasPermission } from "@/lib/permissions";
import { listResults, type CashMovement } from "@/types/domain";

const field = "h-10 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm";
const err = (e: unknown) => e instanceof ApiError ? e.message : "Connexion au serveur impossible.";
const amount = (value: string, currency: string) => `${value} ${currency}`;

export function CashPage() {
  const { user } = useSession(); const site = user?.active_establishment_id ?? ""; const qc = useQueryClient();
  const [opening, setOpening] = useState(""); const [openingComment, setOpeningComment] = useState(""); const [closeSession, setCloseSession] = useState(""); const [counted, setCounted] = useState(""); const [comment, setComment] = useState("");
  const [movementOpen, setMovementOpen] = useState(false); const [movementType, setMovementType] = useState("CASH_IN"); const [movementAmount, setMovementAmount] = useState(""); const [movementNote, setMovementNote] = useState("");
  const registers = useQuery({ queryKey: ["cash-registers", site], queryFn: ({ signal }) => domainApi.cashRegisters({ establishment_id: site }, signal), enabled: Boolean(site) });
  const sessions = useQuery({ queryKey: ["cash-sessions", site], queryFn: ({ signal }) => domainApi.cashSessions({ status: "OPEN" }, signal), enabled: Boolean(site) });
  const session = listResults(sessions.data).find((s) => s.establishment === site);
  const summary = useQuery({ queryKey: ["cash-summary", session?.id], queryFn: ({ signal }) => domainApi.cashSummary(session!.id, signal), enabled: Boolean(session?.id) });
  const movements = useQuery({ queryKey: ["cash-movements", session?.id], queryFn: ({ signal }) => domainApi.cashMovements(session!.id, signal), enabled: Boolean(session?.id) });
  const refresh = async () => { await Promise.all([qc.invalidateQueries({ queryKey: ["cash-sessions"] }), qc.invalidateQueries({ queryKey: ["cash-summary"] }), qc.invalidateQueries({ queryKey: ["cash-movements"] })]); };
  const open = useMutation({ mutationFn: ({ id, data }: { id: string; data: Record<string, unknown> }) => domainApi.openCashSession(id, data), onSuccess: async () => { await refresh(); setOpening(""); toast.success("Session de caisse ouverte."); }, onError: (e) => toast.error(err(e)) });
  const close = useMutation({ mutationFn: ({ id, data }: { id: string; data: Record<string, unknown> }) => domainApi.closeCashSession(id, data), onSuccess: async () => { await refresh(); setCloseSession(""); setCounted(""); toast.success("Session clôturée par le serveur."); }, onError: (e) => toast.error(err(e)) });
  const movement = useMutation({ mutationFn: ({ id, data }: { id: string; data: Record<string, unknown> }) => domainApi.createCashMovement(id, data), onSuccess: async () => { await refresh(); setMovementOpen(false); toast.success("Mouvement enregistré."); }, onError: (e) => toast.error(err(e)) });
  const columns: Column<CashMovement>[] = [
    { key: "date", header: "Date", cell: (m) => new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short" }).format(new Date(m.created_at)) },
    { key: "type", header: "Opération", cell: (m) => m.movement_type },
    { key: "amount", header: "Montant", cell: (m) => amount(m.amount, m.currency) },
    { key: "description", header: "Description", cell: (m) => m.description || m.reference || "—" },
    { key: "user", header: "Responsable", cell: (m) => m.created_by },
  ];
  return <><PageHeader title="Caisse" description="Sessions, mouvements et clôtures validés par le backend." />
    {!site ? <ErrorState title="Aucun établissement actif" detail="Sélectionnez un établissement." /> : registers.isLoading || sessions.isLoading ? <LoadingState label="Chargement de la caisse…" /> : registers.isError || sessions.isError ? <ErrorState title="Impossible de charger la caisse" detail={err(registers.error ?? sessions.error)} action={<Button variant="outline" onClick={() => { registers.refetch(); sessions.refetch(); }}>Réessayer</Button>} /> : session ? <>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3"><div><h2 className="text-lg font-semibold">Session ouverte · {session.cash_register_name}</h2><p className="text-sm muted">Caissier : {session.opened_by} · depuis {new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium", timeStyle: "short" }).format(new Date(session.opened_at))}</p></div><div className="flex gap-2">{hasPermission(user, "manage_cash_movements") && <Button variant="outline" onClick={() => setMovementOpen(true)}>Ajouter un mouvement</Button>}{hasPermission(user, "close_cash_session") && <Button onClick={() => setCloseSession(session.id)}>Clôturer</Button>}</div></div>
      {summary.isLoading ? <LoadingState label="Chargement du récapitulatif…" /> : summary.isError ? <ErrorState title="Récapitulatif indisponible" detail={err(summary.error)} /> : summary.data && <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{[["Fonds initial", summary.data.opening_amount], ["Entrées", summary.data.total_in], ["Sorties", summary.data.total_out], ["Solde théorique", summary.data.theoretical_amount]].map(([name, value]) => <div className="panel p-4" key={name}><p className="text-sm muted">{name}</p><p className="mt-2 text-xl font-semibold">{amount(value, summary.data!.currency)}</p></div>)}</div>}
      <DataTable rows={movements.data ?? []} columns={columns} emptyTitle="Aucun mouvement" emptyDetail="Les opérations de cette session apparaîtront ici." />
    </> : <div className="panel p-5"><h2 className="font-semibold">Aucune session ouverte</h2><p className="mt-1 text-sm muted">Choisissez une caisse de l’établissement pour ouvrir une session.</p><div className="mt-4 space-y-3">{listResults(registers.data).filter((r) => r.establishment === site && r.is_active).map((r) => <form key={r.id} className="flex flex-wrap items-end gap-3 border-t border-[var(--border)] pt-3" onSubmit={(e) => { e.preventDefault(); open.mutate({ id: r.id, data: { opening_amount: opening, comment: openingComment } }); }}><div className="min-w-36 flex-1"><label className="text-xs muted">{r.name} · {r.currency}</label><input required min="0" step="0.01" inputMode="decimal" type="number" className={`${field} mt-1 w-full`} value={opening} onChange={(e) => setOpening(e.target.value)} placeholder="Fonds initial" /></div><input className={field} value={openingComment} onChange={(e) => setOpeningComment(e.target.value)} placeholder="Note (facultative)" /><Button type="submit" disabled={!hasPermission(user, "open_cash_session") || open.isPending}>{open.isPending ? "Ouverture…" : "Ouvrir la caisse"}</Button></form>)}</div>{listResults(registers.data).length === 0 && <p className="mt-3 text-sm muted">Aucune caisse configurée n’est retournée pour cet établissement.</p>}</div>}
    {closeSession && <FormDialog open title="Clôturer la caisse" onClose={() => setCloseSession("")}><form className="space-y-4" onSubmit={(e) => { e.preventDefault(); close.mutate({ id: closeSession, data: { counted_amount: counted, comment } }); }}><p className="text-sm muted">Le montant théorique reste calculé par le backend. Les opérations en attente peuvent empêcher la clôture.</p><label className="block text-sm">Montant compté<input required type="number" min="0" step="0.01" className={`${field} mt-1 w-full`} value={counted} onChange={(e) => setCounted(e.target.value)} /></label><label className="block text-sm">Commentaire<textarea className={`${field} mt-1 w-full py-2`} value={comment} onChange={(e) => setComment(e.target.value)} /></label>{close.isError && <p role="alert" className="text-sm text-red-600">{err(close.error)}</p>}<div className="flex justify-end gap-2"><Button variant="outline" type="button" onClick={() => setCloseSession("")}>Annuler</Button><Button type="submit" disabled={close.isPending}>{close.isPending ? "Clôture…" : "Confirmer la clôture"}</Button></div></form></FormDialog>}
    {movementOpen && session && <FormDialog open title="Mouvement manuel" onClose={() => setMovementOpen(false)}><form className="space-y-4" onSubmit={(e) => { e.preventDefault(); movement.mutate({ id: session.id, data: { movement_type: movementType, amount: movementAmount, description: movementNote } }); }}><label className="block text-sm">Type<select className={`${field} mt-1 w-full`} value={movementType} onChange={(e) => setMovementType(e.target.value)}><option value="CASH_IN">Entrée d’espèces</option><option value="CASH_OUT">Sortie d’espèces</option></select></label><label className="block text-sm">Montant<input required type="number" min="0.01" step="0.01" className={`${field} mt-1 w-full`} value={movementAmount} onChange={(e) => setMovementAmount(e.target.value)} /></label><label className="block text-sm">Motif<input required className={`${field} mt-1 w-full`} value={movementNote} onChange={(e) => setMovementNote(e.target.value)} /></label>{movement.isError && <p className="text-sm text-red-600">{err(movement.error)}</p>}<div className="flex justify-end gap-2"><Button type="button" variant="outline" onClick={() => setMovementOpen(false)}>Annuler</Button><Button type="submit" disabled={movement.isPending}>Enregistrer</Button></div></form></FormDialog>}
  </>;
}
