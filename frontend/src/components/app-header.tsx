"use client";

import { Moon, Search, Sun } from "lucide-react";
import { useTheme } from "next-themes";
import { EstablishmentSwitcher } from "@/components/establishment-switcher";
import { NotificationCenter } from "@/components/notification-center";
import { UserMenu } from "@/components/user-menu";

export function AppHeader() {
  const { theme, setTheme } = useTheme();
  return <header className="sticky top-0 z-20 flex h-[76px] items-center justify-between gap-3 border-b border-[var(--border)] bg-[var(--surface)]/95 px-4 backdrop-blur sm:px-7">
    <div className="flex min-w-0 items-center gap-3"><EstablishmentSwitcher /><label className="hidden h-10 w-64 items-center gap-2 rounded-xl border border-[var(--border)] px-3 text-sm muted md:flex"><Search className="size-4" /><input aria-label="Recherche globale" placeholder="Rechercher…" className="w-full bg-transparent outline-none" /><kbd className="rounded border border-[var(--border)] px-1 text-[10px]">⌘ K</kbd></label></div>
    <div className="flex items-center gap-1 sm:gap-2"><NotificationCenter /><button onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label="Changer de thème" className="grid size-10 place-items-center rounded-xl muted hover:bg-black/5 dark:hover:bg-white/5">{theme === "dark" ? <Sun className="size-[18px]" /> : <Moon className="size-[18px]" />}</button><UserMenu /></div>
  </header>;
}
