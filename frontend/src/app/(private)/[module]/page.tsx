import { notFound } from "next/navigation";
import { PermissionGate } from "@/components/permission-gate";
import { PageHeader } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/states";

const modules: Record<string, { title: string; description: string; permissions: string[] }> = {
  clients: { title: "Clients", description: "Dossiers et relations clients", permissions: ["view_client", "manage_members"] },
  subscriptions: { title: "Abonnements", description: "Formules et adhésions", permissions: ["view_subscription", "manage_subscriptions"] },
  payments: { title: "Paiements", description: "Encaissements et opérations de paiement", permissions: ["view_payment", "manage_payments"] },
  cash: { title: "Caisse", description: "Sessions et mouvements de caisse", permissions: ["view_cashsession", "manage_payments"] },
  attendance: { title: "Présences", description: "Suivi des accès et de la fréquentation", permissions: ["view_attendance", "manage_attendance"] },
  coaches: { title: "Coaches", description: "Profils et disponibilités des coaches", permissions: ["view_coachprofile", "manage_coaching"] },
  training: { title: "Entraînements", description: "Programmes et séances", permissions: ["view_trainingprogram", "manage_coaching"] },
  nutrition: { title: "Nutrition", description: "Programmes et suivi nutritionnel", permissions: ["view_nutritionprogram", "manage_coaching"] },
  inventory: { title: "Stocks", description: "Produits, mouvements et inventaires", permissions: ["view_product", "manage_inventory"] },
  sales: { title: "Ventes", description: "Ventes et retours", permissions: ["view_sale", "manage_inventory"] },
  suppliers: { title: "Fournisseurs", description: "Fournisseurs et commandes d’achat", permissions: ["view_supplier", "manage_inventory"] },
  notifications: { title: "Notifications", description: "Notifications et livraisons", permissions: ["view_notification"] },
  reports: { title: "Rapports", description: "Rapports d’activité et financiers", permissions: ["view_reports", "view_financial_reports"] },
  users: { title: "Utilisateurs", description: "Comptes et membres de votre équipe", permissions: ["view_user", "manage_users", "manage_staff"] },
  establishments: { title: "Établissements", description: "Sites accessibles à votre organisation", permissions: ["view_establishment", "manage_establishments"] },
};

for (const implemented of ["clients", "subscriptions", "payments", "cash", "attendance", "coaches", "training", "nutrition"]) delete modules[implemented];

export function generateStaticParams() { return Object.keys(modules).map((module) => ({ module })); }
export const dynamicParams = false;

export default async function ModulePage({ params }: { params: Promise<{ module: string }> }) {
  const { module } = await params;
  const page = modules[module];
  if (!page) notFound();
  return <PermissionGate permissions={page.permissions}><PageHeader title={page.title} description={page.description} /><EmptyState title="Module prêt à connecter" detail="Les routes du backend existent, mais les vues de gestion dédiées seront livrées dans les prochaines étapes. Aucune donnée n’est simulée." /></PermissionGate>;
}
