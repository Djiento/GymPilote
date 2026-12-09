import Link from "next/link";
import { ShieldX } from "lucide-react";

export default function ForbiddenPage() { return <div className="panel mx-auto max-w-xl p-10 text-center"><ShieldX className="mx-auto size-10 text-orange-600" /><p className="mt-4 text-sm font-semibold text-orange-700">Erreur 403</p><h1 className="mt-2 text-2xl font-semibold">Accès refusé</h1><p className="mt-2 text-sm muted">Votre compte ne dispose pas des droits nécessaires pour consulter cette page.</p><Link href="/dashboard" className="button-primary mt-6 inline-flex rounded-xl px-4 py-2 text-sm font-semibold">Retour au tableau de bord</Link></div>; }
