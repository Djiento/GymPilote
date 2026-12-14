"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, Apple, BarChart3, Bell, Box, CalendarDays, ChevronLeft, ClipboardList, CreditCard, Dumbbell, Home, Users, Wallet, Warehouse, Settings, Building2 } from "lucide-react";
import { useState } from "react";
import { useSession } from "@/hooks/use-session";
import { hasAnyPermission } from "@/lib/permissions";
import Image from "next/image";
import { useEstablishmentBranding } from "@/providers/establishment-branding";

export const navigationLinks = [
  { label: "Tableau de bord", href: "/dashboard", icon: Home, permissions: [] },
  { label: "Clients", href: "/clients", icon: Users, permissions: ["view_client", "add_client", "change_client"] },
  { label: "Abonnements", href: "/subscriptions", icon: ClipboardList, permissions: ["view_subscription", "add_subscription", "renew_subscription"] },
  { label: "Paiements", href: "/payments", icon: CreditCard, permissions: ["view_payment", "add_payment", "confirm_payment"] },
  { label: "Caisse", href: "/cash", icon: Wallet, permissions: ["view_cash", "open_cash_session", "close_cash_session"] },
  { label: "Présences", href: "/attendance", icon: Activity, permissions: ["view_attendance", "register_attendance_entry", "register_attendance_exit"] },
  { label: "Coaches", href: "/coaches", icon: Dumbbell, permissions: ["view_coachprofile", "manage_coaching"] },
  { label: "Entraînements", href: "/training", icon: CalendarDays, permissions: ["view_trainingprogram", "manage_coaching"] },
  { label: "Nutrition", href: "/nutrition", icon: Apple, permissions: ["view_nutritionprogram", "manage_coaching"] },
  { label: "Stocks", href: "/inventory", icon: Warehouse, permissions: ["view_inventory", "manage_inventory"] },
  { label: "Ventes", href: "/sales/pos", icon: Box, permissions: ["view_sales", "manage_sales"] },
  { label: "Fournisseurs", href: "/suppliers", icon: Building2, permissions: ["view_supplier", "manage_inventory"] },
  { label: "Notifications", href: "/notifications", icon: Bell, permissions: ["view_notifications", "manage_notifications"] },
  { label: "Rapports", href: "/reports", icon: BarChart3, permissions: ["view_sales", "view_inventory", "view_financial_reports"] },
  { label: "Utilisateurs", href: "/users", icon: Users, permissions: ["view_user", "manage_users", "manage_staff"] },
  { label: "Établissements", href: "/establishments", icon: Building2, permissions: ["view_establishment", "manage_establishments"] },
  { label: "Paramètres", href: "/settings", icon: Settings, permissions: [] },
];

export function AppSidebar() {
  const pathname = usePathname();
  const { user } = useSession();
  const branding = useEstablishmentBranding();
  const [collapsed, setCollapsed] = useState(false);
  const owner = user?.roles.includes("OWNER") ?? false;
  const activeEstablishment = user?.establishments.find((site) => site.id === user.active_establishment_id);
  const brandName = branding?.display_name || activeEstablishment?.name || "GymPilote";
  return <aside className={`fixed inset-y-0 left-0 z-30 hidden flex-col border-r border-[var(--border)] bg-[var(--surface)] transition-[width] duration-200 lg:flex ${collapsed ? "w-[78px]" : "w-[252px]"}`}>
    <div className="flex h-[76px] items-center gap-3 border-b border-[var(--border)] px-5"><div className="relative grid size-9 shrink-0 place-items-center overflow-hidden rounded-xl bg-orange-500 text-white" style={{ backgroundColor: "var(--accent)" }}>{branding?.logo_url ? <Image src={branding.logo_url} alt={`Logo ${brandName}`} fill sizes="36px" unoptimized className="object-contain" /> : <Dumbbell className="size-5" />}</div>{!collapsed && <div className="min-w-0"><div className="truncate font-bold tracking-tight" style={{ color: "var(--brand-secondary, inherit)" }}>{brandName}</div><div className="text-[11px] muted">GymPilote · gestion fitness</div></div>}</div>
    <nav className="flex-1 space-y-1 overflow-y-auto px-3 py-4" aria-label="Navigation principale">{navigationLinks.filter((item) => owner || hasAnyPermission(user, item.permissions)).map(({ label, href, icon: Icon }) => {
      const active = pathname === href || (href !== "/dashboard" && pathname.startsWith(`${href}/`));
      return <Link key={href} href={href} title={collapsed ? label : undefined} aria-current={active ? "page" : undefined} className={`flex h-10 items-center gap-3 rounded-xl px-3 text-sm transition-colors ${active ? "bg-orange-50 font-semibold text-orange-700 dark:bg-orange-950/40 dark:text-orange-300" : "muted hover:bg-black/5 hover:text-[var(--foreground)] dark:hover:bg-white/5"}`}><Icon className="size-[18px] shrink-0" />{!collapsed && <span>{label}</span>}</Link>;
    })}</nav>
    <button onClick={() => setCollapsed(!collapsed)} className="m-3 flex h-10 items-center justify-center gap-2 rounded-xl border border-[var(--border)] text-xs muted hover:text-[var(--foreground)]" aria-label={collapsed ? "Déplier le menu" : "Replier le menu"}><ChevronLeft className={`size-4 transition-transform ${collapsed ? "rotate-180" : ""}`} />{!collapsed && "Réduire le menu"}</button>
  </aside>;
}
