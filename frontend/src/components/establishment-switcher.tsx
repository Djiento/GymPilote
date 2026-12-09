"use client";

import { Building2, ChevronDown, LoaderCircle } from "lucide-react";
import { toast } from "sonner";
import { useSession } from "@/hooks/use-session";

export function EstablishmentSwitcher() {
  const { user, selectEstablishment } = useSession();
  const current = user?.establishments.find((item) => item.id === user.active_establishment_id) ?? user?.establishments[0];
  if (!user?.establishments.length) return <div className="flex items-center gap-2 text-sm muted"><Building2 className="size-4" /><span className="hidden sm:inline">Aucun établissement</span></div>;
  return <label className="relative flex h-10 max-w-[220px] items-center gap-2 rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm"><Building2 className="size-4 shrink-0 text-orange-600" /><select aria-label="Établissement actif" value={current?.id ?? ""} disabled={selectEstablishment.isPending} onChange={(event) => selectEstablishment.mutate(event.target.value, { onSuccess: () => toast.success("Établissement actif modifié"), onError: (error) => toast.error(error.message) })} className="max-w-[150px] appearance-none truncate bg-transparent pr-5 font-medium outline-none"><option value="" disabled>Choisir un établissement</option>{user.establishments.map((site) => <option key={site.id} value={site.id}>{site.name}</option>)}</select>{selectEstablishment.isPending ? <LoaderCircle className="absolute right-2 size-3 animate-spin" /> : <ChevronDown className="pointer-events-none absolute right-2 size-3" />}</label>;
}
