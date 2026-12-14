"use client";

import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { PageHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { FilterBar } from "@/components/ui/filter-bar";
import { FormDialog } from "@/components/ui/form-dialog";
import { Pagination } from "@/components/ui/pagination";
import { SearchInput } from "@/components/ui/search-input";
import { StatusBadge } from "@/components/ui/status-badge";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { useSession, SESSION_KEY } from "@/hooks/use-session";
import { hasPermission } from "@/lib/permissions";
import { settingsApi, type AccountRecord, type EstablishmentMembershipRecord, type StaffInvitationRecord } from "@/lib/settings-api";

type MembershipScope = EstablishmentMembershipRecord & { establishment_id: string; establishment_name: string };

async function getAllEstablishments(signal?: AbortSignal) {
  const first = await settingsApi.establishments({ page: 1 }, signal);
  const count = first.count ?? first.results.length;
  if (count <= first.results.length) return first.results;
  const pageCount = Math.ceil(count / 25);
  const pages = await Promise.all(Array.from({ length: pageCount - 1 }, (_, index) => settingsApi.establishments({ page: index + 2 }, signal)));
  return [ ...first.results, ...pages.flatMap((page) => page.results) ];
}

export function UsersPage() {
  const { user } = useSession();
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [establishmentFilter, setEstablishmentFilter] = useState("");
  const [selected, setSelected] = useState<AccountRecord | null>(null);
  const [editOpen, setEditOpen] = useState(false);
  const [inviteOpen, setInviteOpen] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [membershipEstablishmentId, setMembershipEstablishmentId] = useState("");
  const [membershipRole, setMembershipRole] = useState("RECEPTIONIST");
  const [inviteForm, setInviteForm] = useState({ establishment_id: "", email: "", first_name: "", last_name: "", role: "RECEPTIONIST" });
  const [editForm, setEditForm] = useState({ first_name: "", last_name: "", phone: "" });
  const [createForm, setCreateForm] = useState({
    email: "",
    first_name: "",
    last_name: "",
    phone: "",
    is_active: true,
    assignments: [] as { establishment_id: string; role: string }[],
  });
  const [currentTime, setCurrentTime] = useState<number | null>(null);

  useEffect(() => {
    const updateCurrentTime = () => setCurrentTime(Date.now());
    updateCurrentTime();
    const intervalId = window.setInterval(updateCurrentTime, 60_000);
    return () => window.clearInterval(intervalId);
  }, []);

  const canManageAccounts = Boolean(user && (user.roles.includes("OWNER") || hasPermission(user, "manage_users") || hasPermission(user, "manage_staff")));
  const accounts = useQuery({ queryKey: ["users", "accounts", page, search], queryFn: ({ signal }) => settingsApi.accounts({ page, search }, signal), enabled: canManageAccounts });
  const establishments = useQuery({ queryKey: ["users", "establishments"], queryFn: ({ signal }) => getAllEstablishments(signal), enabled: canManageAccounts });
  const roles = useQuery({ queryKey: ["users", "roles"], queryFn: ({ signal }) => settingsApi.roles(signal), enabled: canManageAccounts });
  const memberships = useQuery({
    queryKey: ["users", "memberships", establishments.data?.map((item) => item.id).join(",")],
    queryFn: async ({ signal }) => {
      const scoped: MembershipScope[] = [];
      for (const establishment of establishments.data ?? []) {
        let membershipPage = 1;
        while (membershipPage <= 100) {
          const result = await settingsApi.establishmentMembers(establishment.id, membershipPage, signal);
          scoped.push(...result.results.map((membership) => ({ ...membership, establishment_id: establishment.id, establishment_name: establishment.settings?.display_name || establishment.name })));
          if (!result.next) break;
          membershipPage += 1;
        }
      }
      return scoped;
    },
    enabled: canManageAccounts && Boolean(establishments.data),
  });
  const invitations = useQuery({
    queryKey: ["users", "invitations", establishments.data?.map((item) => item.id).join(",")],
    queryFn: async ({ signal }) => {
      const scoped: Array<StaffInvitationRecord & { establishment_id: string; establishment_name: string }> = [];
      for (const establishment of establishments.data ?? []) {
        let invitationPage = 1;
        while (invitationPage <= 100) {
          const result = await settingsApi.establishmentInvitations(establishment.id, invitationPage, signal);
          scoped.push(...result.results.map((invitation) => ({ ...invitation, establishment_id: establishment.id, establishment_name: establishment.settings?.display_name || establishment.name })));
          if (!result.next) break;
          invitationPage += 1;
        }
      }
      return scoped;
    },
    enabled: canManageAccounts && Boolean(establishments.data),
  });
  const history = useQuery({
    queryKey: ["users", "history", selected?.id],
    queryFn: ({ signal }) => settingsApi.accountHistory(selected!.id, 1, signal),
    enabled: Boolean(selected && canManageAccounts),
  });

  const editAccount = useMutation({
    mutationFn: () => settingsApi.updateAccount(selected!.id, editForm),
    onSuccess: async () => {
      toast.success("Profil utilisateur mis à jour.");
      setEditOpen(false);
      await queryClient.invalidateQueries({ queryKey: ["users", "accounts"] });
      await queryClient.invalidateQueries({ queryKey: SESSION_KEY });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const createAccount = useMutation({
    mutationFn: () => settingsApi.createAccount(createForm),
    onSuccess: async (result) => {
      toast.success(
        result.invitations.length
          ? "Compte créé et invitations envoyées."
          : "Compte créé.",
      );
      setCreateOpen(false);
      setCreateForm({ email: "", first_name: "", last_name: "", phone: "", is_active: true, assignments: [] });
      await queryClient.invalidateQueries({ queryKey: ["users", "accounts"] });
      await queryClient.invalidateQueries({ queryKey: ["users", "memberships"] });
      await queryClient.invalidateQueries({ queryKey: ["users", "invitations"] });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const setActive = useMutation({
    mutationFn: ({ id, active }: { id: string; active: boolean }) => settingsApi.setAccountActive(id, active),
    onSuccess: async (result) => {
      toast.success(result.detail);
      await queryClient.invalidateQueries({ queryKey: ["users", "accounts"] });
      await queryClient.invalidateQueries({ queryKey: SESSION_KEY });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const createInvitation = useMutation({
    mutationFn: () => settingsApi.createEstablishmentInvitation(inviteForm.establishment_id, {
      email: inviteForm.email,
      first_name: inviteForm.first_name,
      last_name: inviteForm.last_name,
      role: inviteForm.role,
    }),
    onSuccess: async () => {
      toast.success("Invitation créée; le lien est envoyé selon la configuration email du serveur.");
      setInviteOpen(false);
      setInviteForm({ establishment_id: "", email: "", first_name: "", last_name: "", role: "RECEPTIONIST" });
      await queryClient.invalidateQueries({ queryKey: ["users", "invitations"] });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const assignMembership = useMutation({
    mutationFn: ({ account, establishmentId, role }: { account: AccountRecord; establishmentId: string; role: string }) =>
      settingsApi.createEstablishmentMember(establishmentId, { email: account.email, role }),
    onSuccess: async () => {
      toast.success("Affectation enregistrée.");
      await queryClient.invalidateQueries({ queryKey: ["users", "memberships"] });
      await queryClient.invalidateQueries({ queryKey: SESSION_KEY });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const updateMembership = useMutation({
    mutationFn: ({ establishmentId, memberId, role }: { establishmentId: string; memberId: string; role: string }) =>
      settingsApi.updateEstablishmentMember(establishmentId, memberId, { role }),
    onSuccess: async () => {
      toast.success("Rôle d’affectation mis à jour.");
      await queryClient.invalidateQueries({ queryKey: ["users", "memberships"] });
      await queryClient.invalidateQueries({ queryKey: SESSION_KEY });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const removeMembership = useMutation({
    mutationFn: ({ establishmentId, memberId }: { establishmentId: string; memberId: string }) =>
      settingsApi.removeEstablishmentMember(establishmentId, memberId),
    onSuccess: async () => {
      toast.success("Affectation désactivée.");
      await queryClient.invalidateQueries({ queryKey: ["users", "memberships"] });
      await queryClient.invalidateQueries({ queryKey: SESSION_KEY });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const revokeInvitation = useMutation({
    mutationFn: ({ establishmentId, invitationId }: { establishmentId: string; invitationId: string }) => settingsApi.revokeEstablishmentInvitation(establishmentId, invitationId),
    onSuccess: async (result) => {
      toast.success(result.detail);
      await queryClient.invalidateQueries({ queryKey: ["users", "invitations"] });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const resendInvitation = useMutation({
    mutationFn: ({ establishmentId, invitationId }: { establishmentId: string; invitationId: string }) =>
      settingsApi.resendEstablishmentInvitation(establishmentId, invitationId),
    onSuccess: async () => {
      toast.success("Invitation renvoyée avec un nouveau lien.");
      await queryClient.invalidateQueries({ queryKey: ["users", "invitations"] });
    },
    onError: (error: Error) => toast.error(error.message),
  });

  const membershipsByAccount = useMemo(() => {
    const map = new Map<string, MembershipScope[]>();
    for (const membership of memberships.data ?? []) {
      const account = (accounts.data?.results ?? []).find((item) => item.email.toLowerCase() === membership.email.toLowerCase());
      if (!account) continue;
      map.set(account.id, [...(map.get(account.id) ?? []), membership]);
    }
    return map;
  }, [memberships.data, accounts.data]);

  const filteredAccounts = useMemo(() => (accounts.data?.results ?? []).filter((account) => {
    if (statusFilter === "active" && !account.is_active) return false;
    if (statusFilter === "inactive" && account.is_active) return false;
    const accountMemberships = membershipsByAccount.get(account.id) ?? [];
    if (roleFilter && !accountMemberships.some((membership) => membership.role === roleFilter) && !(roleFilter === "OWNER" && account.id === user?.id)) return false;
    if (establishmentFilter && !accountMemberships.some((membership) => membership.establishment_id === establishmentFilter)) return false;
    return true;
  }), [accounts.data, membershipsByAccount, roleFilter, statusFilter, establishmentFilter, user?.id]);

  const openEdit = (account: AccountRecord) => {
    setSelected(account);
    setEditForm({ first_name: account.first_name, last_name: account.last_name, phone: account.phone });
    setEditOpen(true);
  };
  const openInvite = (establishmentId = "") => {
    setInviteForm({ establishment_id: establishmentId || establishments.data?.[0]?.id || "", email: "", first_name: "", last_name: "", role: "RECEPTIONIST" });
    setInviteOpen(true);
  };

  if (!canManageAccounts) {
    return <><PageHeader title="Utilisateurs" description="Gestion des comptes et des affectations de l’organisation." /><EmptyState title="Accès refusé" detail="Le gestionnaire des utilisateurs doit disposer de manage_users ou manage_staff." /></>;
  }

  const roleOptions = (roles.data ?? []).filter((role) => role.code !== "OWNER");

  return <><PageHeader title="Utilisateurs" description="Comptes, rôles par établissement et invitations réelles." />
    <div className="panel p-4 sm:p-5">
      <FilterBar>
        <SearchInput value={search} onChange={(value) => { setSearch(value); setPage(1); }} placeholder="Nom, email ou téléphone" />
        <select aria-label="Filtre rôle" value={roleFilter} onChange={(event) => setRoleFilter(event.target.value)} className="h-10 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm"><option value="">Tous les rôles</option>{(roles.data ?? []).map((role) => <option key={role.code} value={role.code}>{role.label}</option>)}</select>
        <select aria-label="Filtre établissement" value={establishmentFilter} onChange={(event) => setEstablishmentFilter(event.target.value)} className="h-10 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm"><option value="">Tous les établissements</option>{establishments.data?.map((item) => <option key={item.id} value={item.id}>{item.settings?.display_name || item.name}</option>)}</select>
        <select aria-label="Filtre statut" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)} className="h-10 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm"><option value="">Tous les statuts</option><option value="active">Actifs</option><option value="inactive">Désactivés</option></select>
        <Button variant="outline" onClick={() => setCreateOpen(true)}>Créer un utilisateur</Button>
        <Button onClick={() => openInvite()}>Inviter un utilisateur</Button>
      </FilterBar>
      {accounts.isLoading || establishments.isLoading || memberships.isLoading ? <LoadingState label="Chargement des utilisateurs…" /> : accounts.isError || establishments.isError || memberships.isError ? <ErrorState title="Utilisateurs indisponibles" detail="Le serveur n’a pas pu charger les comptes ou leurs affectations." /> :
        <><DataTable<AccountRecord>
          rows={filteredAccounts}
          emptyTitle="Aucun utilisateur"
          emptyDetail="Aucun compte ne correspond aux filtres actuels."
          columns={[
            { key: "identity", header: "Utilisateur", cell: (account) => <button type="button" onClick={() => { setSelected(account); setEditForm({ first_name: account.first_name, last_name: account.last_name, phone: account.phone }); }} className="text-left"><span className="block font-medium">{[account.first_name, account.last_name].filter(Boolean).join(" ") || "Sans nom"}</span><span className="text-xs muted">{account.email}</span></button> },
            { key: "phone", header: "Téléphone", cell: (account) => account.phone || "—" },
            { key: "roles", header: "Rôle(s)", cell: (account) => {
              const accountMemberships = membershipsByAccount.get(account.id) ?? [];
              const labels = accountMemberships.map((membership) => `${membership.role}${membership.is_active ? "" : " (inactif)"}`);
              if (account.id === user?.id) labels.unshift("OWNER");
              return labels.length ? <span className="text-xs">{labels.join(" · ")}</span> : "—";
            } },
            { key: "establishments", header: "Établissements", cell: (account) => {
              const names = (membershipsByAccount.get(account.id) ?? []).filter((membership) => membership.is_active).map((membership) => membership.establishment_name);
              return names.length ? <span className="text-xs">{names.join(", ")}</span> : "—";
            } },
            { key: "status", header: "Statut", cell: (account) => <StatusBadge status={account.is_active ? "active" : "inactive"} label={account.is_active ? "Actif" : "Désactivé"} /> },
            { key: "actions", header: "Actions", cell: (account) => <div className="flex flex-wrap gap-2">
              <Button variant="outline" size="sm" onClick={() => openEdit(account)}>Modifier</Button>
              <ConfirmDialog
                trigger={<Button variant={account.is_active ? "destructive" : "outline"} size="sm">{account.is_active ? "Désactiver" : "Activer"}</Button>}
                title={`${account.is_active ? "Désactiver" : "Activer"} le compte`}
                description={account.is_active ? "Le compte sera désactivé sans supprimer son historique ni ses affectations." : "Le compte pourra de nouveau se connecter selon ses memberships actives."}
                confirmLabel={account.is_active ? "Désactiver" : "Activer"}
                onConfirm={() => setActive.mutate({ id: account.id, active: !account.is_active })}
              />
            </div> },
          ]}
        />
        {(accounts.data?.count ?? 0) > 25 && <Pagination page={page} pageCount={Math.ceil((accounts.data?.count ?? 0) / 25)} onPageChange={setPage} />}
        </>
      }
    </div>

    {selected && <div className="mt-5 panel p-5">
      <div className="flex flex-wrap items-start justify-between gap-3"><div><h2 className="font-semibold">{[selected.first_name, selected.last_name].filter(Boolean).join(" ") || selected.email}</h2><p className="text-sm muted">{selected.email}</p></div><Button variant="outline" onClick={() => openEdit(selected)}>Modifier la fiche</Button></div>
      <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2"><div><dt className="muted">Téléphone</dt><dd>{selected.phone || "Non renseigné"}</dd></div><div><dt className="muted">Créé le</dt><dd>{new Date(selected.created_at).toLocaleString("fr-FR")}</dd></div><div><dt className="muted">Dernière activité</dt><dd>{selected.last_login ? new Date(selected.last_login).toLocaleString("fr-FR") : "Non disponible"}</dd></div><div><dt className="muted">Statut</dt><dd>{selected.is_active ? "Actif" : "Désactivé"}</dd></div></dl>
      <div className="mt-5"><h3 className="text-sm font-semibold">Accès par établissement</h3>{(membershipsByAccount.get(selected.id) ?? []).length ? <div className="mt-2 divide-y divide-[var(--border)]">{(membershipsByAccount.get(selected.id) ?? []).map((membership) => <div key={membership.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm"><span><strong>{membership.establishment_name}</strong> · {membership.role}</span>{membership.is_active ? <div className="flex items-center gap-2"><select aria-label={`Rôle de ${membership.establishment_name}`} defaultValue={membership.role} onChange={(event) => updateMembership.mutate({ establishmentId: membership.establishment_id, memberId: membership.id, role: event.target.value })} className="h-9 rounded-lg border border-[var(--border)] bg-[var(--surface)] px-2">{roleOptions.map((role) => <option key={role.code} value={role.code}>{role.label}</option>)}</select><ConfirmDialog trigger={<Button variant="outline" size="sm">Retirer</Button>} title="Retirer l’affectation" description={`L’utilisateur sera retiré de « ${membership.establishment_name} » sans suppression de son historique.`} confirmLabel="Retirer" onConfirm={() => removeMembership.mutate({ establishmentId: membership.establishment_id, memberId: membership.id })} /></div> : <StatusBadge status="inactive" label="Désactivé" />}</div>)}</div> : <p className="mt-2 text-sm muted">Aucune membership active ou historique chargée.</p>}
        <div className="mt-4 grid gap-3 rounded-xl border border-[var(--border)] p-3 sm:grid-cols-[1fr_180px_auto]"><select aria-label="Établissement à affecter" value={membershipEstablishmentId} onChange={(event) => setMembershipEstablishmentId(event.target.value)} className="h-10 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm"><option value="">Établissement</option>{establishments.data?.map((item) => <option key={item.id} value={item.id}>{item.settings?.display_name || item.name}</option>)}</select><select aria-label="Rôle à affecter" value={membershipRole} onChange={(event) => setMembershipRole(event.target.value)} className="h-10 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm">{roleOptions.map((role) => <option key={role.code} value={role.code}>{role.label}</option>)}</select><Button disabled={!membershipEstablishmentId || assignMembership.isPending} onClick={() => assignMembership.mutate({ account: selected, establishmentId: membershipEstablishmentId, role: membershipRole })}>Affecter</Button></div>
      </div>
      <div className="mt-5"><h3 className="text-sm font-semibold">Invitations</h3>{invitations.isLoading ? <LoadingState label="Chargement des invitations…" /> : <div className="mt-2 divide-y divide-[var(--border)]">{(invitations.data ?? []).filter((invitation) => invitation.email.toLowerCase() === selected.email.toLowerCase()).map((invitation) => { const status = invitation.accepted_at ? "active" : invitation.revoked_at ? "inactive" : currentTime !== null && new Date(invitation.expires_at).getTime() < currentTime ? "expired" : "pending"; const label = invitation.accepted_at ? "Acceptée" : invitation.revoked_at ? "Révoquée" : status === "expired" ? "Expirée" : "En attente"; return <div key={invitation.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm"><span><strong>{invitation.establishment_name}</strong> · {invitation.role}</span><div className="flex items-center gap-2"><StatusBadge status={status} label={label} />{status === "pending" && <ConfirmDialog trigger={<Button variant="outline" size="sm">Révoquer</Button>} title="Révoquer l’invitation" description="Le lien déjà envoyé ne pourra plus être accepté." confirmLabel="Révoquer" onConfirm={() => revokeInvitation.mutate({ establishmentId: invitation.establishment_id, invitationId: invitation.id })} />}{status !== "active" && <ConfirmDialog trigger={<Button variant="outline" size="sm">Renvoyer</Button>} title="Renvoyer l’invitation" description="Un nouveau lien sera généré et l’ancien lien sera invalidé." confirmLabel="Renvoyer" onConfirm={() => resendInvitation.mutate({ establishmentId: invitation.establishment_id, invitationId: invitation.id })} />}</div></div>; })}</div>}</div>
      <div className="mt-5"><h3 className="text-sm font-semibold">Historique des actions</h3>{history.isLoading ? <LoadingState label="Chargement de l’historique…" /> : history.isError ? <p className="mt-2 text-sm text-red-600">Historique indisponible.</p> : history.data?.results.length ? <div className="mt-2 divide-y divide-[var(--border)]">{history.data.results.map((event) => <div key={event.id} className="py-3 text-sm"><div className="flex flex-wrap justify-between gap-2"><strong>{event.action}</strong><span className="muted">{new Date(event.created_at).toLocaleString("fr-FR")}</span></div><p className="mt-1 text-xs muted">{event.actor_email ? `Auteur : ${event.actor_email}` : "Auteur non disponible"}{event.establishment_name ? ` · ${event.establishment_name}` : ""}</p></div>)}</div> : <p className="mt-2 text-sm muted">Aucune action enregistrée.</p>}</div>
    </div>}

    <FormDialog open={createOpen} title="Créer un utilisateur" onClose={() => setCreateOpen(false)}>
      <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); createAccount.mutate(); }}>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="block text-sm font-medium">Prénom<input className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={createForm.first_name} onChange={(event) => setCreateForm((current) => ({ ...current, first_name: event.target.value }))} /></label>
          <label className="block text-sm font-medium">Nom<input className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={createForm.last_name} onChange={(event) => setCreateForm((current) => ({ ...current, last_name: event.target.value }))} /></label>
        </div>
        <label className="block text-sm font-medium">Adresse e-mail<input required type="email" className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={createForm.email} onChange={(event) => setCreateForm((current) => ({ ...current, email: event.target.value }))} /></label>
        <label className="block text-sm font-medium">Téléphone<input className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={createForm.phone} onChange={(event) => setCreateForm((current) => ({ ...current, phone: event.target.value }))} /></label>
        <label className="flex items-center gap-3 text-sm"><input type="checkbox" checked={createForm.is_active} onChange={(event) => setCreateForm((current) => ({ ...current, is_active: event.target.checked }))} className="size-4 accent-orange-600" />Compte actif</label>
        <div className="space-y-3"><div className="flex items-center justify-between"><h3 className="text-sm font-semibold">Affectations</h3><Button type="button" variant="outline" size="sm" onClick={() => setCreateForm((current) => ({ ...current, assignments: [...current.assignments, { establishment_id: establishments.data?.[0]?.id ?? "", role: "RECEPTIONIST" }] }))}>Ajouter</Button></div>{createForm.assignments.map((assignment, index) => <div key={index} className="grid gap-2 sm:grid-cols-[1fr_180px_auto]"><select aria-label="Établissement" value={assignment.establishment_id} onChange={(event) => setCreateForm((current) => ({ ...current, assignments: current.assignments.map((item, itemIndex) => itemIndex === index ? { ...item, establishment_id: event.target.value } : item) }))} className="h-10 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm"><option value="">Établissement</option>{establishments.data?.map((item) => <option key={item.id} value={item.id}>{item.settings?.display_name || item.name}</option>)}</select><select aria-label="Rôle" value={assignment.role} onChange={(event) => setCreateForm((current) => ({ ...current, assignments: current.assignments.map((item, itemIndex) => itemIndex === index ? { ...item, role: event.target.value } : item) }))} className="h-10 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm">{roleOptions.map((role) => <option key={role.code} value={role.code}>{role.label}</option>)}</select><Button type="button" variant="outline" size="sm" onClick={() => setCreateForm((current) => ({ ...current, assignments: current.assignments.filter((_, itemIndex) => itemIndex !== index) }))}>Retirer</Button></div>)}</div>
        <p className="text-xs muted">Aucun mot de passe partagé n’est créé. Le nouvel utilisateur recevra une invitation pour définir son mot de passe.</p>
        <div className="flex justify-end"><Button disabled={createAccount.isPending || !createForm.assignments.length}>{createAccount.isPending ? "Création…" : "Créer et inviter"}</Button></div>
      </form>
    </FormDialog>

    <FormDialog open={editOpen} title="Modifier l’utilisateur" onClose={() => setEditOpen(false)}>
      <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); editAccount.mutate(); }}>
        <label className="block text-sm font-medium">Prénom<input className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={editForm.first_name} onChange={(event) => setEditForm((current) => ({ ...current, first_name: event.target.value }))} /></label>
        <label className="block text-sm font-medium">Nom<input className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={editForm.last_name} onChange={(event) => setEditForm((current) => ({ ...current, last_name: event.target.value }))} /></label>
        <label className="block text-sm font-medium">Téléphone<input className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={editForm.phone} onChange={(event) => setEditForm((current) => ({ ...current, phone: event.target.value }))} /></label>
        <div className="flex justify-end"><Button disabled={editAccount.isPending}>{editAccount.isPending ? "Enregistrement…" : "Enregistrer"}</Button></div>
      </form>
    </FormDialog>

    <FormDialog open={inviteOpen} title="Inviter un utilisateur" onClose={() => setInviteOpen(false)}>
      <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); createInvitation.mutate(); }}>
        <label className="block text-sm font-medium">Établissement<select required className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={inviteForm.establishment_id} onChange={(event) => setInviteForm((current) => ({ ...current, establishment_id: event.target.value }))}><option value="">Sélectionner</option>{establishments.data?.map((item) => <option key={item.id} value={item.id}>{item.settings?.display_name || item.name}</option>)}</select></label>
        <label className="block text-sm font-medium">Adresse email<input required type="email" className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={inviteForm.email} onChange={(event) => setInviteForm((current) => ({ ...current, email: event.target.value }))} /></label>
        <div className="grid gap-4 sm:grid-cols-2"><label className="block text-sm font-medium">Prénom<input className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={inviteForm.first_name} onChange={(event) => setInviteForm((current) => ({ ...current, first_name: event.target.value }))} /></label><label className="block text-sm font-medium">Nom<input className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={inviteForm.last_name} onChange={(event) => setInviteForm((current) => ({ ...current, last_name: event.target.value }))} /></label></div>
        <label className="block text-sm font-medium">Rôle<select className="mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={inviteForm.role} onChange={(event) => setInviteForm((current) => ({ ...current, role: event.target.value }))}>{roleOptions.map((role) => <option key={role.code} value={role.code}>{role.label}</option>)}</select></label>
        <p className="text-xs muted">Le serveur envoie réellement l’invitation selon sa configuration email. L’absence de livraison ne sera pas masquée ici.</p>
        <div className="flex justify-end"><Button disabled={createInvitation.isPending}>{createInvitation.isPending ? "Création…" : "Créer l’invitation"}</Button></div>
      </form>
    </FormDialog>
  </>;
}
