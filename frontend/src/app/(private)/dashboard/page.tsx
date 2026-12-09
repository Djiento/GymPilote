import { Activity, CreditCard, Users, Wallet } from "lucide-react";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/states";

const cards = [
  { title: "Clients actifs", description: "Suivi des dossiers clients", icon: Users },
  { title: "Abonnements", description: "Activité des adhésions", icon: Activity },
  { title: "Recettes", description: "Synthèse financière", icon: Wallet },
  { title: "Paiements", description: "Encaissements récents", icon: CreditCard },
];

export default function DashboardPage() {
  return <><PageHeader title="Tableau de bord" description="Vue d’ensemble de votre établissement." /><section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{cards.map(({ title, description, icon: Icon }) => <article key={title} title={description} className="panel p-5 shadow-soft"><div className="flex items-center justify-between"><span className="text-sm font-medium muted">{title}</span><span className="grid size-9 place-items-center rounded-xl bg-orange-50 text-orange-600 dark:bg-orange-950/40 dark:text-orange-300"><Icon className="size-[18px]" /></span></div><p className="mt-5 text-sm muted">Les indicateurs s’afficheront lorsque les données du tableau de bord seront connectées.</p><p className="mt-3 text-[11px] font-medium uppercase tracking-wider text-orange-700 dark:text-orange-300">Aucune donnée chargée</p></article>)}</section><section className="mt-5 grid gap-5 xl:grid-cols-[1.5fr_1fr]"><div className="panel min-h-72 p-5"><h2 className="font-semibold">Activité de l’établissement</h2><p className="mt-1 text-sm muted">Évolution des opérations</p><div className="mt-6"><EmptyState title="Graphique indisponible" detail="Les API de synthèse seront reliées dans une prochaine étape. Aucun chiffre de démonstration n’est affiché." /></div></div><div className="panel min-h-72 p-5"><h2 className="font-semibold">Alertes et activité récente</h2><p className="mt-1 text-sm muted">Éléments nécessitant votre attention</p><div className="mt-6"><EmptyState title="Rien à afficher pour le moment" detail="Les alertes et notifications apparaîtront ici une fois les sources correspondantes connectées." /></div></div></section></>;
}
