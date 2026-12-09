"use client";

import Link from "next/link";
import { useDeferredValue, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, UserRound, Users } from "lucide-react";
import { toast } from "sonner";
import { ClientForm } from "@/features/clients/client-form";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DataTable, type Column } from "@/components/ui/data-table";
import { FilterBar } from "@/components/ui/filter-bar";
import { FormDialog } from "@/components/ui/form-dialog";
import { PageHeader } from "@/components/ui/page-header";
import { Pagination } from "@/components/ui/pagination";
import { SearchInput } from "@/components/ui/search-input";
import { ErrorState, LoadingState } from "@/components/ui/states";
import { StatusBadge } from "@/components/ui/status-badge";
import { Button } from "@/components/ui/button";
import { useSession } from "@/hooks/use-session";
import { domainApi } from "@/lib/domain-api";
import { ApiError } from "@/lib/api";
import { listCount, listResults, type ClientRecord } from "@/types/domain";
import { hasPermission } from "@/lib/permissions";

const PAGE_SIZE = 25;
const statusLabels: Record<ClientRecord["status"], string> = { ACTIVE: "Actif", INACTIVE: "Inactif", BLOCKED: "Bloqué", ARCHIVED: "Archivé" };
const errorText = (error: unknown) => error instanceof ApiError ? error.message : "Une erreur réseau est survenue.";

export default function ClientsPage() {
  const { user } = useSession();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const delayedSearch = useDeferredValue(search);
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [createOpen, setCreateOpen] = useState(false);
  const siteId = user?.active_establishment_id ?? "";
  const query = useQuery({ queryKey: ["clients", siteId, delayedSearch, status, page], queryFn: ({ signal }) => domainApi.clients({ establishment_id: siteId, search: delayedSearch, status, page }, signal), enabled: Boolean(siteId) });
  const create = useMutation({ mutationFn: domainApi.createClient, onSuccess: async (client) => { await queryClient.invalidateQueries({ queryKey: ["clients"] }); setCreateOpen(false); if (client.possible_duplicates?.length) toast.warning(`Dossier créé (${client.code}); le serveur a signalé des dossiers similaires à vérifier.`); else toast.success(`Dossier ${client.code} créé.`); }, onError: (error) => toast.error(errorText(error)) });
  const archive = useMutation({ mutationFn: domainApi.archiveClient, onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: ["clients"] }); toast.success("Client archivé."); }, onError: (error) => toast.error(errorText(error)) });

  const columns: Column<ClientRecord>[] = [
    { key: "client", header: "Client", cell: (client) => <Link href={`/clients/${client.id}`} className="flex min-w-48 items-center gap-3 font-medium hover:text-orange-700"><span className="grid size-10 shrink-0 place-items-center rounded-full bg-orange-100 text-xs font-bold text-orange-700" style={client.profile_photo ? { backgroundImage: `url(${JSON.stringify(client.profile_photo).slice(1, -1)})`, backgroundSize: "cover", backgroundPosition: "center" } : undefined} aria-label={client.profile_photo ? `Photo de ${client.first_name} ${client.last_name}` : undefined}>{!client.profile_photo && <UserRound className="size-4" />}</span><span><span className="block">{client.first_name} {client.last_name}</span><span className="block text-xs muted">{client.code}</span></span></Link> },
    { key: "contact", header: "Coordonnées", cell: (client) => <span className="block min-w-36"><span className="block">{client.phone}</span><span className="block text-xs muted">{client.email || "—"}</span></span> },
    { key: "sex", header: "Sexe", cell: (client) => ({ FEMALE: "Femme", MALE: "Homme", OTHER: "Autre", UNSPECIFIED: "Non précisé", "": "—" }[client.sex]) },
    { key: "created", header: "Inscription", cell: (client) => new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium" }).format(new Date(client.created_at)) },
    { key: "status", header: "Statut", cell: (client) => <StatusBadge status={client.status === "ACTIVE" ? "active" : client.status === "BLOCKED" ? "expired" : client.status === "ARCHIVED" ? "inactive" : "pending"} label={statusLabels[client.status]} /> },
    { key: "actions", header: "", cell: (client) => <div className="flex justify-end gap-2"><Link href={`/clients/${client.id}`} className="rounded-lg border border-[var(--border)] px-3 py-1.5 text-xs">Fiche</Link>{client.status !== "ARCHIVED" && hasPermission(user, "archive_client") && <ConfirmDialog trigger={<button className="rounded-lg border border-[var(--border)] px-3 py-1.5 text-xs text-red-700">Archiver</button>} title="Archiver ce dossier ?" description={`Le dossier ${client.code} sera archivé; aucune donnée ne sera supprimée.`} confirmLabel="Archiver" onConfirm={async () => { await archive.mutateAsync(client.id); }} />}</div> },
  ];
  const clients = listResults(query.data);
  const total = listCount(query.data);
  const canCreate = hasPermission(user, "add_client") || user?.roles.includes("OWNER");

  return <><PageHeader title="Clients" description="Dossiers clients rattachés à l’établissement actif.">{canCreate && <Button onClick={() => setCreateOpen(true)}><Plus className="size-4" />Nouveau client</Button>}</PageHeader>
    <div className="panel mb-5 p-4"><FilterBar><SearchInput value={search} onChange={(value) => { setSearch(value); setPage(1); }} placeholder="Nom, code, téléphone ou e-mail" label="Rechercher un client" /><select aria-label="Filtrer par statut" value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }} className="h-10 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm"><option value="">Tous les statuts</option><option value="ACTIVE">Actif</option><option value="INACTIVE">Inactif</option><option value="BLOCKED">Bloqué</option><option value="ARCHIVED">Archivé</option></select><span className="ml-auto flex items-center gap-2 text-sm muted"><Users className="size-4" />{total} dossier{total > 1 ? "s" : ""}</span></FilterBar></div>
    {!siteId ? <ErrorState title="Aucun établissement actif" detail="Sélectionnez un établissement pour afficher les dossiers clients." /> : query.isLoading ? <LoadingState label="Chargement des clients…" /> : query.isError ? <ErrorState title="Impossible de charger les clients" detail={errorText(query.error)} action={<Button variant="outline" onClick={() => query.refetch()}>Réessayer</Button>} /> : <><DataTable rows={clients} columns={columns} emptyTitle="Aucun client trouvé" emptyDetail="Modifiez les filtres ou créez un nouveau dossier client." />{total > PAGE_SIZE && <div className="mt-3"><Pagination page={page} pageCount={Math.ceil(total / PAGE_SIZE)} onPageChange={setPage} /></div>}</>}
    <FormDialog open={createOpen} title="Créer un dossier client" onClose={() => setCreateOpen(false)}><ClientForm onSubmit={(body) => create.mutate(body)} onCancel={() => setCreateOpen(false)} pending={create.isPending} error={create.error ? errorText(create.error) : undefined} /></FormDialog>
  </>;
}
