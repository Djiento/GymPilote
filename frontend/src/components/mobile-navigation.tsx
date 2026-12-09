"use client";

import Link from "next/link";
import { Menu } from "lucide-react";
import { navigationLinks } from "@/components/app-sidebar";
import { useSession } from "@/hooks/use-session";
import { hasAnyPermission } from "@/lib/permissions";

export function MobileNavigation() {
  const { user } = useSession();
  const owner = user?.roles.includes("OWNER") ?? false;
  return <details className="border-b border-[var(--border)] bg-[var(--surface)] px-4 py-2 lg:hidden"><summary className="flex cursor-pointer list-none items-center gap-2 py-2 text-sm font-medium"><Menu className="size-4" />Navigation</summary><nav aria-label="Navigation mobile" className="grid max-h-[55vh] grid-cols-2 gap-1 overflow-y-auto pb-2">{navigationLinks.filter((item) => owner || hasAnyPermission(user, item.permissions)).map(({ label, href, icon: Icon }) => <Link key={href} href={href} className="flex items-center gap-2 rounded-lg px-2 py-2 text-sm muted hover:bg-black/5 dark:hover:bg-white/5"><Icon className="size-4 shrink-0" />{label}</Link>)}</nav></details>;
}
