"use client";

import { useEffect } from "react";
import { usePathname, useRouter } from "next/navigation";
import { AppHeader } from "@/components/app-header";
import { AppSidebar } from "@/components/app-sidebar";
import { MobileNavigation } from "@/components/mobile-navigation";
import { Breadcrumbs } from "@/components/breadcrumbs";
import { LoadingState } from "@/components/ui/states";
import { useSession } from "@/hooks/use-session";
import { EstablishmentBrandingProvider } from "@/providers/establishment-branding";

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, isLoading, isError } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const clientOnly = Boolean(user && user.roles.length === 1 && user.roles.includes("CLIENT"));
  useEffect(() => { if (!isLoading && !user) router.replace(`/login?next=${encodeURIComponent(pathname)}`); }, [isLoading, user, router, pathname]);
  useEffect(() => { if (!isLoading && clientOnly) router.replace("/portal"); }, [isLoading, clientOnly, router]);
  if (isLoading) return <div className="grid min-h-screen place-items-center"><LoadingState label="Vérification de votre session…" /></div>;
  if (!user) return <div className="grid min-h-screen place-items-center px-6"><div className="max-w-md text-center"><h1 className="font-semibold">{isError ? "Connexion expirée" : "Redirection…"}</h1><p className="mt-2 text-sm muted">{isError ? "Connectez-vous de nouveau pour continuer." : "Ouverture de la connexion."}</p><button onClick={() => router.replace("/login")} className="button-primary mt-4 rounded-xl px-4 py-2 text-sm font-semibold">Aller à la connexion</button></div></div>;
  if (clientOnly) return <div className="grid min-h-screen place-items-center"><LoadingState label="Ouverture de votre espace adhérent…" /></div>;
  return <EstablishmentBrandingProvider><div className="min-h-screen"><AppSidebar /><div className="min-h-screen lg:pl-[252px]"><AppHeader /><MobileNavigation /><main className="mx-auto w-full max-w-[1500px] p-4 sm:p-7"><Breadcrumbs />{children}</main><footer className="px-7 pb-6 text-center text-xs muted">GymPilote · Gestion locale et sécurisée de votre salle</footer></div></div></EstablishmentBrandingProvider>;
}
