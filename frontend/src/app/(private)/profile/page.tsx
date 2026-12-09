"use client";

import { PageHeader } from "@/components/ui/page-header";
import { useSession } from "@/hooks/use-session";
import { LoadingState } from "@/components/ui/states";

export default function ProfilePage() {
  const { user, isLoading } = useSession();
  if (isLoading || !user) return <LoadingState />;
  return <><PageHeader title="Mon profil" description="Informations de votre compte et accès attribués." /><div className="grid gap-5 lg:grid-cols-[1fr_1fr]"><section className="panel p-6"><h2 className="font-semibold">Informations du compte</h2><dl className="mt-5 divide-y divide-[var(--border)]">{[["Nom", `${user.first_name} ${user.last_name}`.trim() || "Non renseigné"], ["E-mail", user.email], ["Téléphone", user.phone || "Non renseigné"], ["Rôle(s)", user.roles.join(", ") || "Aucun rôle renseigné"]].map(([key, value]) => <div key={key} className="flex flex-wrap justify-between gap-2 py-3 text-sm"><dt className="muted">{key}</dt><dd className="font-medium">{value}</dd></div>)}</dl><p className="mt-4 text-xs muted">Les modifications de profil seront disponibles dans une prochaine livraison.</p></section><section className="panel p-6"><h2 className="font-semibold">Établissements accessibles</h2>{user.establishments.length ? <ul className="mt-4 space-y-3">{user.establishments.map((item) => <li key={item.id} className="rounded-xl border border-[var(--border)] p-4"><p className="font-medium">{item.name}</p><p className="mt-1 text-xs muted">{item.organization_name} · {item.role}</p></li>)}</ul> : <p className="mt-4 text-sm muted">Aucun établissement n’est associé à ce compte.</p>}</section></div></>;
}
