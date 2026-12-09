"use client";

import Link from "next/link";
import { ChevronRight } from "lucide-react";
import { usePathname } from "next/navigation";
import { navigationLinks } from "@/components/app-sidebar";

export function Breadcrumbs() {
  const pathname = usePathname();
  const segments = pathname.split("/").filter(Boolean);
  const titleByPath = new Map(navigationLinks.map((item) => [item.href, item.label]));
  titleByPath.set("/profile", "Mon profil");
  const currentLabel = titleByPath.get(pathname) ?? segments.at(-1)?.replaceAll("-", " ") ?? "Accueil";
  if (pathname === "/dashboard") return null;
  return <nav aria-label="Fil d’Ariane" className="mb-5 flex items-center gap-2 text-xs"><Link className="muted hover:text-[var(--foreground)]" href="/dashboard">Tableau de bord</Link><ChevronRight className="size-3 muted" /><span aria-current="page" className="font-medium capitalize">{currentLabel}</span></nav>;
}
