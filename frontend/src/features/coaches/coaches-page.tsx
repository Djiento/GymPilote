"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { PageHeader } from "@/components/ui/page-header";
import { DataTable, type Column } from "@/components/ui/data-table";
import { SearchInput } from "@/components/ui/search-input";
import { ErrorState, LoadingState } from "@/components/ui/states";
import { Button } from "@/components/ui/button";
import { useSession } from "@/hooks/use-session";
import { domainApi } from "@/lib/domain-api";
import { hasPermission } from "@/lib/permissions";
import { listResults } from "@/types/domain";
import type { CoachProfile } from "@/types/training";
import { ApiError } from "@/lib/api";

const issue = (e: unknown) => e instanceof ApiError ? e.message : "La requête vers le serveur a échoué.";

export function CoachesPage() {
  const { user } = useSession(); const qc = useQueryClient(); const establishmentId = user?.active_establishment_id;
  const [search, setSearch] = useState(""); const [showForm, setShowForm] = useState(false); const [accountSearch, setAccountSearch] = useState("");
  const coaches = useQuery({ queryKey: ["training-coaches"], queryFn: ({ signal }) => domainApi.coaches(signal) });
  const accounts = useQuery({ queryKey: ["coach-accounts", accountSearch, establishmentId], queryFn: ({ signal }) => domainApi.accounts({ search: accountSearch, establishment_id: establishmentId, page_size: 50 }, signal), enabled: showForm && Boolean(establishmentId) });
  const create = useMutation({ mutationFn: domainApi.createCoach, onSuccess: async () => { await qc.invalidateQueries({ queryKey: ["training-coaches"] }); setShowForm(false); toast.success("Profil coach créé."); }, onError: (e) => toast.error(issue(e)) });
  const rows = useMemo(() => listResults(coaches.data).filter((c) => `${c.professional_phone} ${c.bio} ${c.certifications}`.toLowerCase().includes(search.toLowerCase())), [coaches.data, search]);
  const columns: Column<CoachProfile>[] = [
    { key: "coach", header: "Coach", cell: (c) => <Link className="font-medium text-orange-700 hover:underline" href={`/coaches/${c.id}`}>Profil {c.user.slice(0, 8)}</Link> },
    { key: "phone", header: "Téléphone", cell: (c) => c.professional_phone || "—" },
    { key: "specialties", header: "Spécialités", cell: (c) => c.specialties.length ? c.specialties.join(", ") : "—" },
    { key: "experience", header: "Expérience", cell: (c) => c.experience_years == null ? "—" : `${c.experience_years} ans` },
    { key: "status", header: "Statut", cell: (c) => c.is_active ? "Actif" : "Suspendu" },
  ];
  if (coaches.isLoading) return <LoadingState label="Chargement des coachs…" />;
  if (coaches.isError) return <ErrorState title="Liste des coachs indisponible" detail={issue(coaches.error)} />;
  return <><PageHeader title="Coachs" description="Profils, compétences et affectations visibles selon vos autorisations.">{hasPermission(user, "manage_coachprofile") && <Button onClick={() => setShowForm((v) => !v)}>{showForm ? "Fermer" : "Créer un profil coach"}</Button>}</PageHeader>
    {showForm && <form className="panel mb-5 grid gap-3 p-5 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); const fd = new FormData(e.currentTarget); create.mutate({ user: String(fd.get("user_id")), establishment_ids: [establishmentId], professional_phone: String(fd.get("professional_phone")), bio: String(fd.get("bio")), certifications: String(fd.get("certifications")) }); }}>
      <div className="sm:col-span-2"><p className="font-medium">Associer un compte coach existant</p><p className="mt-1 text-sm muted">Le compte doit déjà avoir le rôle coach. La règle est vérifiée par Django.</p></div>
      <label className="text-sm">Rechercher un compte<input className="mt-1 h-10 w-full rounded-xl border bg-transparent px-3" value={accountSearch} onChange={(e) => setAccountSearch(e.target.value)} placeholder="Nom ou e-mail" /></label>
      <label className="text-sm">Compte autorisé<select name="user_id" required className="mt-1 h-10 w-full rounded-xl border bg-[var(--surface)] px-3"><option value="">Sélectionner un compte</option>{listResults(accounts.data).map((a) => <option key={a.id} value={a.id}>{a.first_name} {a.last_name} · {a.email}</option>)}</select></label>
      <label className="text-sm">Téléphone professionnel<input name="professional_phone" className="mt-1 h-10 w-full rounded-xl border bg-transparent px-3" /></label>
      <label className="text-sm">Certifications<textarea name="certifications" className="mt-1 w-full rounded-xl border bg-transparent p-3" rows={2} /></label>
      <label className="text-sm sm:col-span-2">Présentation<textarea name="bio" className="mt-1 w-full rounded-xl border bg-transparent p-3" rows={2} /></label>
      <div className="flex justify-end gap-2 sm:col-span-2"><Button type="button" variant="outline" onClick={() => setShowForm(false)}>Annuler</Button><Button disabled={create.isPending || !establishmentId}>{create.isPending ? "Création…" : "Créer"}</Button></div>
      {create.isError && <p role="alert" className="text-sm text-red-600 sm:col-span-2">{issue(create.error)}</p>}
    </form>}
    <div className="mb-4 max-w-md"><SearchInput value={search} onChange={setSearch} placeholder="Rechercher dans les coachs chargés" /></div>
    <DataTable rows={rows} columns={columns} emptyTitle="Aucun coach accessible" emptyDetail="La liste est limitée aux profils que l’API autorise pour votre compte." />
  </>;
}
