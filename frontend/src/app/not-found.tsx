import Link from "next/link";
import { SearchX } from "lucide-react";

export default function NotFound() { return <main className="grid min-h-screen place-items-center p-6"><div className="text-center"><SearchX className="mx-auto size-10 text-orange-500" /><p className="mt-4 text-sm font-semibold text-orange-700">Erreur 404</p><h1 className="mt-2 text-2xl font-semibold">Page introuvable</h1><p className="mt-2 text-sm muted">Cette page n’existe pas ou a été déplacée.</p><Link href="/" className="button-primary mt-6 inline-flex rounded-xl px-4 py-2 text-sm font-semibold">Retour à l’accueil</Link></div></main>; }
