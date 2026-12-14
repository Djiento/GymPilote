"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { PageHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DataTable } from "@/components/ui/data-table";
import { FilterBar } from "@/components/ui/filter-bar";
import { FormDialog } from "@/components/ui/form-dialog";
import { Pagination } from "@/components/ui/pagination";
import { SearchInput } from "@/components/ui/search-input";
import { StatusBadge } from "@/components/ui/status-badge";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states";
import { useSession, SESSION_KEY } from "@/hooks/use-session";
import { hasPermission } from "@/lib/permissions";
import { settingsApi, type EstablishmentRecord } from "@/lib/settings-api";

async function getAllEstablishments(signal?: AbortSignal) {
  const first = await settingsApi.establishments({ page: 1 }, signal);
  const count = first.count ?? first.results.length;
  if (count <= first.results.length) return first.results;
  const pages = await Promise.all(Array.from({ length: Math.ceil(count / 25) - 1 }, (_, index) => settingsApi.establishments({ page: index + 2 }, signal)));
  return [...first.results, ...pages.flatMap((page) => page.results)];
}

const currencies = ["XOF", "XAF", "EUR", "USD", "GHS", "NGN"];

export function EstablishmentsPage() {
  const { user, selectEstablishment } = useSession();
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [page, setPage] = useState(1);
  const [createOpen, setCreateOpen] = useState(false);
  const [editOpen, setEditOpen] = useState(false);
  const [selected, setSelected] = useState<EstablishmentRecord | null>(null);
  const [createForm, setCreateForm] = useState({ organization_id: "", name: "", code: "" });
  const [editForm, setEditForm] = useState({ name: "", code: "", display_name: "", email: "", phone: "", address: "", city: "", country: "Bénin", currency: "XOF", timezone: "Africa/Porto-Novo", receipt_footer: "", allow_online_booking: true });

  const isOwner = Boolean(user?.roles.includes("OWNER"));
  const canCreate = isOwner;
  const canManageEstablishments = Boolean(user && (isOwner || hasPermission(user, "manage_establishments") || hasPermission(user, "manage_settings")));

  const organizations = useQuery({
    queryKey: ["establishments", "organizations"],
    queryFn: async ({ signal }) => {
      const first = await settingsApi.organizations(1, signal);
      if (first.count <= first.results.length) return first.results;
      const pages = await Promise.all(Array.from({ length: Math.ceil(first.count / 25) - 1 }, (_, index) => settingsApi.organizations(index + 2, signal)));
      return [...first.results, ...pages.flatMap((page) => page.results)];
    },
    enabled: canCreate,
  });
  const establishments = useQuery({
    queryKey: ["establishments", "list"],
    queryFn: ({ signal }) => getAllEstablishments(signal),
  });

  const createEstablishment = useMutation({
    mutationFn: () => settingsApi.createEstablishment(createForm.organization_id, { name: createForm.name, code: createForm.code }),
    onSuccess: async () => {
      toast.success("Établissement créé.");
      setCreateOpen(false);
      setCreateForm({ organization_id: organizations.data?.[0]?.id ?? "", name: "", code: "" });
      await queryClient.invalidateQueries({ queryKey: ["establishments", "list"] });
      await queryClient.invalidateQueries({ queryKey: ["settings", "establishments-list"] });
      await queryClient.invalidateQueries({ queryKey: SESSION_KEY });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const saveEstablishment = useMutation({
    mutationFn: async () => {
      if (!selected) throw new Error("Établissement indisponible.");
      const access = user?.establishments.find((entry) => entry.id === selected.id);
      const canRename = isOwner || access?.role === "OWNER" || access?.permissions.includes("manage_establishments");
      const canConfigure = isOwner || access?.role === "OWNER" || access?.permissions.includes("manage_settings");
      if (canRename) await settingsApi.updateEstablishment(selected.id, { name: editForm.name, code: editForm.code });
      if (canConfigure) {
        return settingsApi.updateEstablishmentSettings(selected.id, {
          display_name: editForm.display_name,
          email: editForm.email,
          phone: editForm.phone,
          address: editForm.address,
          city: editForm.city,
          country: editForm.country,
          currency: editForm.currency,
          timezone: editForm.timezone,
          receipt_footer: editForm.receipt_footer,
          allow_online_booking: editForm.allow_online_booking,
        });
      }
      throw new Error("Vous ne disposez d’aucune permission de modification pour cet établissement.");
    },
    onSuccess: async () => {
      toast.success("Établissement et paramètres enregistrés.");
      setEditOpen(false);
      await queryClient.invalidateQueries({ queryKey: ["establishments", "list"] });
      await queryClient.invalidateQueries({ queryKey: ["settings", "establishment"] });
      await queryClient.invalidateQueries({ queryKey: ["settings", "establishments-list"] });
      await queryClient.invalidateQueries({ queryKey: SESSION_KEY });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const setActive = useMutation({
    mutationFn: ({ id, active }: { id: string; active: boolean }) => settingsApi.setEstablishmentActive(id, active),
    onSuccess: async (result) => {
      toast.success(result.detail);
      await queryClient.invalidateQueries({ queryKey: ["establishments", "list"] });
      await queryClient.invalidateQueries({ queryKey: ["settings", "establishments-list"] });
      await queryClient.invalidateQueries({ queryKey: SESSION_KEY });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const selectActive = useMutation({
    mutationFn: (id: string) => selectEstablishment.mutateAsync(id),
    onSuccess: async () => {
      toast.success("Établissement actif modifié.");
      await queryClient.invalidateQueries({ queryKey: SESSION_KEY });
    },
    onError: (error: Error) => toast.error(error.message),
  });

  const filtered = useMemo(() => (establishments.data ?? []).filter((item) => {
    if (statusFilter === "active" && !item.is_active) return false;
    if (statusFilter === "inactive" && item.is_active) return false;
    const settings = item.settings;
    const text = [item.name, item.code, settings?.display_name, settings?.address, settings?.city, settings?.country, settings?.email, settings?.phone].filter(Boolean).join(" ").toLowerCase();
    return text.includes(search.trim().toLowerCase());
  }), [establishments.data, search, statusFilter]);
  const pageSize = 25;
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize));
  const visible = filtered.slice((page - 1) * pageSize, page * pageSize);
  const selectedAccess = selected ? user?.establishments.find((entry) => entry.id === selected.id) : undefined;
  const canRenameSelected = Boolean(isOwner || selectedAccess?.role === "OWNER" || selectedAccess?.permissions.includes("manage_establishments"));
  const canConfigureSelected = Boolean(isOwner || selectedAccess?.role === "OWNER" || selectedAccess?.permissions.includes("manage_settings"));

  const openCreate = () => {
    setCreateForm({ organization_id: organizations.data?.[0]?.id ?? "", name: "", code: "" });
    setCreateOpen(true);
  };
  const openEdit = (item: EstablishmentRecord) => {
    const settings = item.settings;
    setSelected(item);
    setEditForm({
      name: item.name,
      code: item.code,
      display_name: settings?.display_name ?? "",
      email: settings?.email ?? "",
      phone: settings?.phone ?? "",
      address: settings?.address ?? "",
      city: settings?.city ?? "",
      country: settings?.country ?? "Bénin",
      currency: settings?.currency ?? "XOF",
      timezone: settings?.timezone ?? "Africa/Porto-Novo",
      receipt_footer: settings?.receipt_footer ?? "",
      allow_online_booking: settings?.allow_online_booking ?? true,
    });
    setEditOpen(true);
  };

  if (!canManageEstablishments) {
    return <><PageHeader title="Établissements" description="Gestion des sites de l’organisation." /><EmptyState title="Accès refusé" detail="La gestion des établissements nécessite view_establishment ou les permissions de gestion associées." /></>;
  }

  return <><PageHeader title="Établissements" description="Création, configuration, branding, statut et établissement actif." />
    <div className="panel p-4 sm:p-5">
      <FilterBar>
        <SearchInput value={search} onChange={(value) => { setSearch(value); setPage(1); }} placeholder="Nom, code, ville ou email" />
        <select aria-label="Filtre statut" value={statusFilter} onChange={(event) => { setStatusFilter(event.target.value); setPage(1); }} className="h-10 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm"><option value="">Tous les statuts</option><option value="active">Actifs</option><option value="inactive">Inactifs</option></select>
        {canCreate && <Button onClick={openCreate}>Créer un établissement</Button>}
      </FilterBar>
      {establishments.isLoading ? <LoadingState label="Chargement des établissements…" /> : establishments.isError ? <ErrorState title="Établissements indisponibles" detail="Le serveur n’a pas pu charger les établissements accessibles." /> :
        <>
          <DataTable<EstablishmentRecord>
            rows={visible}
            emptyTitle="Aucun établissement"
            emptyDetail="Aucun établissement ne correspond aux filtres actuels."
            columns={[
              { key: "name", header: "Établissement", cell: (item) => <button type="button" onClick={() => openEdit(item)} className="text-left"><span className="block font-medium">{item.settings?.display_name || item.name}</span><span className="text-xs muted">{item.name} · {item.code}</span></button> },
              { key: "contact", header: "Contact", cell: (item) => <span className="text-xs">{item.settings?.phone || "—"}<span className="block muted">{item.settings?.email || ""}</span></span> },
              { key: "location", header: "Localisation", cell: (item) => <span className="text-xs">{item.settings?.address || "Adresse non renseignée"}<span className="block muted">{item.settings?.city || ""}{item.settings?.country ? ` · ${item.settings.country}` : ""}</span></span> },
              { key: "regional", header: "Devise / fuseau", cell: (item) => <span className="text-xs">{item.settings?.currency || "—"}<span className="block muted">{item.settings?.timezone || "—"}</span></span> },
              { key: "status", header: "Statut", cell: (item) => <StatusBadge status={item.is_active ? "active" : "inactive"} label={item.is_active ? "Actif" : "Inactif"} /> },
              { key: "actions", header: "Actions", className: "min-w-48", cell: (item) => {
                const access = user?.establishments.find((entry) => entry.id === item.id);
                const canManageSite = isOwner || access?.role === "OWNER" || access?.permissions.includes("manage_settings") || access?.permissions.includes("manage_establishments");
                return <div className="flex flex-wrap gap-2">
                  {item.is_active && <Button variant="outline" size="sm" disabled={selectActive.isPending} onClick={() => selectActive.mutate(item.id)}>Activer le contexte</Button>}
                  {canManageSite && <Button variant="outline" size="sm" onClick={() => openEdit(item)}>Modifier</Button>}
                  {canManageSite && <ConfirmDialog
                    trigger={<Button variant={item.is_active ? "destructive" : "outline"} size="sm">{item.is_active ? "Désactiver" : "Réactiver"}</Button>}
                    title={`${item.is_active ? "Désactiver" : "Réactiver"} l’établissement`}
                    description={item.is_active ? "Les données historiques seront conservées. L’établissement ne pourra plus être sélectionné comme contexte actif." : "L’établissement redeviendra visible et pourra être sélectionné selon les affectations."}
                    confirmLabel={item.is_active ? "Désactiver" : "Réactiver"}
                    onConfirm={() => setActive.mutate({ id: item.id, active: !item.is_active })}
                  />}
                </div>;
              } },
            ]}
          />
          {filtered.length > pageSize && <Pagination page={page} pageCount={pageCount} onPageChange={setPage} />}
        </>
      }
    </div>

    <FormDialog open={createOpen} title="Créer un établissement" onClose={() => setCreateOpen(false)}>
      <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); createEstablishment.mutate(); }}>
        <label className="block text-sm font-medium">Organisation<select required className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={createForm.organization_id} onChange={(event) => setCreateForm((current) => ({ ...current, organization_id: event.target.value }))}><option value="">Sélectionner</option>{organizations.data?.map((organization) => <option key={organization.id} value={organization.id}>{organization.name}</option>)}</select></label>
        <label className="block text-sm font-medium">Nom<input required maxLength={180} className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={createForm.name} onChange={(event) => setCreateForm((current) => ({ ...current, name: event.target.value }))} /></label>
        <label className="block text-sm font-medium">Code métier<input required maxLength={30} className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 uppercase" value={createForm.code} onChange={(event) => setCreateForm((current) => ({ ...current, code: event.target.value.toUpperCase() }))} /></label>
        <div className="flex justify-end"><Button disabled={createEstablishment.isPending}>{createEstablishment.isPending ? "Création…" : "Créer"}</Button></div>
      </form>
    </FormDialog>

    <FormDialog open={editOpen} title="Modifier l’établissement" onClose={() => setEditOpen(false)}>
      {selected && <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); saveEstablishment.mutate(); }}>
        <div className="grid gap-4 sm:grid-cols-2"><label className="block text-sm font-medium">Nom<input required maxLength={180} disabled={!canRenameSelected} className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 disabled:opacity-60" value={editForm.name} onChange={(event) => setEditForm((current) => ({ ...current, name: event.target.value }))} /><span className="mt-1 block text-xs muted">Code : {selected.code}</span></label><label className="block text-sm font-medium">Code<input required maxLength={30} disabled={!canRenameSelected} className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 uppercase disabled:opacity-60" value={editForm.code} onChange={(event) => setEditForm((current) => ({ ...current, code: event.target.value.toUpperCase() }))} /></label></div>
        <label className="block text-sm font-medium">Nom d’affichage<input maxLength={180} disabled={!canConfigureSelected} className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 disabled:opacity-60" value={editForm.display_name} onChange={(event) => setEditForm((current) => ({ ...current, display_name: event.target.value }))} /></label>
        <div className="grid gap-4 sm:grid-cols-2"><label className="block text-sm font-medium">E-mail<input type="email" disabled={!canConfigureSelected} className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 disabled:opacity-60" value={editForm.email} onChange={(event) => setEditForm((current) => ({ ...current, email: event.target.value }))} /></label><label className="block text-sm font-medium">Téléphone<input disabled={!canConfigureSelected} className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 disabled:opacity-60" value={editForm.phone} onChange={(event) => setEditForm((current) => ({ ...current, phone: event.target.value }))} /></label><label className="block text-sm font-medium">Ville<input disabled={!canConfigureSelected} className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 disabled:opacity-60" value={editForm.city} onChange={(event) => setEditForm((current) => ({ ...current, city: event.target.value }))} /></label><label className="block text-sm font-medium">Pays<input disabled={!canConfigureSelected} className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 disabled:opacity-60" value={editForm.country} onChange={(event) => setEditForm((current) => ({ ...current, country: event.target.value }))} /></label></div>
        <label className="block text-sm font-medium">Adresse<textarea disabled={!canConfigureSelected} className="mt-1 min-h-20 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3 disabled:opacity-60" value={editForm.address} onChange={(event) => setEditForm((current) => ({ ...current, address: event.target.value }))} /></label>
        <div className="grid gap-4 sm:grid-cols-2"><label className="block text-sm font-medium">Devise opérationnelle<select disabled={!canConfigureSelected} className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 disabled:opacity-60" value={editForm.currency} onChange={(event) => setEditForm((current) => ({ ...current, currency: event.target.value }))}>{currencies.map((currency) => <option key={currency} value={currency}>{currency}</option>)}</select></label><label className="block text-sm font-medium">Fuseau IANA<input disabled={!canConfigureSelected} className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 disabled:opacity-60" value={editForm.timezone} onChange={(event) => setEditForm((current) => ({ ...current, timezone: event.target.value }))} /></label></div>
        <label className="block text-sm font-medium">Pied de reçu<textarea disabled={!canConfigureSelected} className="mt-1 min-h-16 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3 disabled:opacity-60" value={editForm.receipt_footer} onChange={(event) => setEditForm((current) => ({ ...current, receipt_footer: event.target.value }))} /></label>
        <label className="flex items-start gap-3 text-sm"><input type="checkbox" disabled={!canConfigureSelected} checked={editForm.allow_online_booking} onChange={(event) => setEditForm((current) => ({ ...current, allow_online_booking: event.target.checked }))} className="mt-1 size-4 accent-orange-600 disabled:opacity-60" />Autoriser les réservations en ligne</label>
        <p className="text-xs muted">Modifier la devise ne modifie jamais les transactions historiques. Le branding détaillé reste disponible séparément.</p>
        <div className="flex flex-wrap justify-end gap-2"><Link href="/settings/branding" className="rounded-xl border border-[var(--border)] px-4 py-2 text-sm">Branding</Link><Link href="/settings/regional" className="rounded-xl border border-[var(--border)] px-4 py-2 text-sm">Régional</Link><Button disabled={saveEstablishment.isPending || (!canRenameSelected && !canConfigureSelected)}>{saveEstablishment.isPending ? "Enregistrement…" : "Enregistrer"}</Button></div>
      </form>}
    </FormDialog>
  </>;
}
