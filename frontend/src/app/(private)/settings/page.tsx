"use client";

"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import { useTheme } from "next-themes";
import { PageHeader } from "@/components/ui/page-header";

const themes = [{ value: "light", label: "Clair", icon: Sun }, { value: "dark", label: "Sombre", icon: Moon }, { value: "system", label: "Système", icon: Monitor }];
export default function SettingsPage() {
  const { theme, setTheme } = useTheme();
  return <><PageHeader title="Paramètres" description="Préférences de votre interface et informations de l’établissement." /><div className="grid gap-5 lg:grid-cols-[220px_1fr]"><nav className="panel h-fit p-2" aria-label="Sections des paramètres">{["Préférences", "Apparence", "Établissement", "Configuration générale"].map((item, i) => <a key={item} href={i === 1 ? "#apparence" : "#preferences"} className={`block rounded-lg px-3 py-2.5 text-sm ${i === 0 ? "bg-orange-50 font-medium text-orange-700 dark:bg-orange-950/40 dark:text-orange-300" : "muted hover:bg-black/5 dark:hover:bg-white/5"}`}>{item}</a>)}</nav><div className="space-y-5"><section id="apparence" className="panel p-6"><h2 className="font-semibold">Apparence</h2><p className="mt-1 text-sm muted">Choisissez le thème de GymPilote sur cet appareil.</p><div className="mt-5 grid gap-3 sm:grid-cols-3">{themes.map(({ value, label, icon: Icon }) => <button key={value} onClick={() => setTheme(value)} aria-pressed={theme === value} className={`flex items-center gap-3 rounded-xl border p-4 text-sm transition-colors ${theme === value ? "border-orange-400 bg-orange-50 text-orange-800 dark:bg-orange-950/30 dark:text-orange-200" : "border-[var(--border)] hover:border-orange-300"}`}><Icon className="size-5" />{label}</button>)}</div></section><section id="preferences" className="panel p-6"><h2 className="font-semibold">Établissement et configuration</h2><p className="mt-2 text-sm muted">Les paramètres métier apparaîtront ici lorsque les routes correspondantes auront un formulaire frontend. Aucun réglage n’est enregistré pour le moment.</p></section></div></div></>;
}
