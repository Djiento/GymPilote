"use client";

import Link from "next/link";
import { ChevronDown, LogOut, UserRound } from "lucide-react";
import { useSession } from "@/hooks/use-session";

export function UserMenu() {
  const { user, logout } = useSession();
  const initials = `${user?.first_name?.[0] ?? ""}${user?.last_name?.[0] ?? ""}` || user?.email?.[0]?.toUpperCase() || "G";
  return <details className="group relative"><summary className="flex cursor-pointer list-none items-center gap-2 rounded-xl p-1.5 hover:bg-black/5 dark:hover:bg-white/5"><span className="grid size-9 place-items-center rounded-full bg-orange-100 text-xs font-bold text-orange-700">{initials}</span><span className="hidden max-w-32 text-left sm:block"><span className="block truncate text-sm font-medium">{user?.first_name || user?.last_name ? `${user.first_name} ${user.last_name}`.trim() : user?.email}</span><span className="block text-xs muted">{user?.roles[0] ?? "Compte"}</span></span><ChevronDown className="hidden size-4 muted sm:block" /></summary><div className="absolute right-0 top-12 w-52 rounded-xl border border-[var(--border)] bg-[var(--surface)] p-1 shadow-soft"><Link className="flex items-center gap-2 rounded-lg px-3 py-2 text-sm hover:bg-black/5 dark:hover:bg-white/5" href="/profile"><UserRound className="size-4" />Mon profil</Link><button onClick={() => logout.mutate()} disabled={logout.isPending} className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-red-600 hover:bg-red-50 disabled:opacity-60 dark:hover:bg-red-950/30"><LogOut className="size-4" />Déconnexion</button></div></details>;
}
