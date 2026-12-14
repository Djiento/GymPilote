"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { useTheme } from "next-themes";
import { Activity, Apple, Bell, CalendarDays, ClipboardList, CreditCard, Home, LogOut, Moon, Sun, UserRound } from "lucide-react";
import { useSession } from "@/hooks/use-session";
import { portalApi } from "@/lib/portal-api";
import { LoadingState } from "@/components/ui/states";
import { PortalPage, type PortalSection } from "@/features/portal/portal-page";

const links: { section: PortalSection; label: string; href: string; icon: typeof Home }[] = [
  { section: "dashboard", label: "Accueil", href: "/portal", icon: Home },
  { section: "subscription", label: "Abonnement", href: "/portal/subscription", icon: ClipboardList },
  { section: "payments", label: "Paiements", href: "/portal/payments", icon: CreditCard },
  { section: "attendance", label: "Présences", href: "/portal/attendance", icon: Activity },
  { section: "training", label: "Entraînements", href: "/portal/training", icon: CalendarDays },
  { section: "nutrition", label: "Nutrition", href: "/portal/nutrition", icon: Apple },
  { section: "bookings", label: "Réservations", href: "/portal/bookings", icon: CalendarDays },
  { section: "notifications", label: "Notifications", href: "/portal/notifications", icon: Bell },
  { section: "profile", label: "Profil", href: "/portal/profile", icon: UserRound },
];

export function PortalShell({ section }: { section: PortalSection }) {
  const { user, isLoading, logout } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const { theme, setTheme } = useTheme();
  const roleAllowed = user?.roles.includes("CLIENT") ?? false;
  const profile = useQuery({ queryKey: ["portal", user?.id ?? "anonymous", "branding-profile"], queryFn: ({ signal }) => portalApi.profile(signal), enabled: Boolean(user && roleAllowed), retry: false });
  useEffect(() => {
    if (!isLoading && !user) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    else if (!isLoading && user && !roleAllowed) router.replace("/403");
  }, [isLoading, user, roleAllowed, router, pathname]);
  if (isLoading || !user || !roleAllowed) return <div className="grid min-h-screen place-items-center"><LoadingState label="Vérification de votre accès…" /></div>;
  const establishment = profile.data?.establishments[0];
  const name = establishment?.display_name || establishment?.name || "Espace adhérent";
  const brandStyle = {
    "--accent": establishment?.primary_color || "#ef6b35",
    "--brand-secondary": establishment?.secondary_color || "#17202b",
  } as React.CSSProperties;
  return <div className="min-h-screen bg-[var(--background)]" style={brandStyle}>
    <header className="sticky top-0 z-20 border-b border-[var(--border)] bg-[var(--surface)]/95 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-3 px-4 sm:px-6">
        <Link href="/portal" className="flex min-w-0 items-center gap-3" aria-label="Accueil espace adhérent">
          <span className="relative grid size-9 shrink-0 place-items-center overflow-hidden rounded-xl text-white" style={{ backgroundColor: "var(--accent)" }}>{establishment?.logo_url ? <Image src={establishment.logo_url} alt={`Logo ${name}`} fill sizes="36px" unoptimized className="object-contain" /> : <UserRound className="size-5" />}</span>
          <span className="min-w-0"><strong className="block truncate text-sm" style={{ color: "var(--brand-secondary)" }}>{name}</strong><span className="block text-[11px] muted">Mon espace GymPilote</span></span>
        </Link>
        <div className="flex shrink-0 items-center gap-1"><button onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label="Changer le thème" className="grid size-10 place-items-center rounded-xl muted hover:bg-black/5 dark:hover:bg-white/5">{theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}</button><button onClick={() => logout.mutate()} disabled={logout.isPending} className="grid size-10 place-items-center rounded-xl muted hover:bg-black/5 dark:hover:bg-white/5" aria-label="Se déconnecter"><LogOut className="size-4" /></button></div>
      </div>
      <nav aria-label="Navigation espace adhérent" className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-3 pb-2 sm:px-6">{links.map(({ section: itemSection, label, href, icon: Icon }) => <Link key={href} href={href} aria-current={section === itemSection ? "page" : undefined} className={`flex shrink-0 items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium ${section === itemSection ? "bg-orange-50 text-orange-800 dark:bg-orange-950/40 dark:text-orange-200" : "muted hover:bg-black/5 dark:hover:bg-white/5"}`}><Icon className="size-4" />{label}</Link>)}</nav>
    </header>
    <main className="mx-auto max-w-7xl px-4 py-5 sm:px-6 sm:py-8"><PortalPage section={section} /></main>
    <footer className="px-4 pb-6 text-center text-xs muted">{name} · Espace personnel</footer>
  </div>;
}
