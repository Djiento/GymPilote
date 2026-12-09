"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Dumbbell, LoaderCircle, ShieldCheck } from "lucide-react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingState } from "@/components/ui/states";
import { SESSION_KEY } from "@/hooks/use-session";
import { ApiError, api, INITIAL_SETUP_STATUS_KEY } from "@/lib/api";

const schema = z.object({
  full_name: z.string().trim().min(2, "Saisissez votre nom complet.").max(300),
  email: z.email("Entrez une adresse e-mail valide."),
  password: z.string().min(8, "Le mot de passe doit contenir au moins 8 caractères."),
  password_confirmation: z.string(),
  organization_name: z.string().trim().min(2, "Le nom doit contenir au moins deux caractères.").max(180),
  establishment_name: z.string().trim().min(2, "Le nom doit contenir au moins deux caractères.").max(180),
}).refine((values) => values.password === values.password_confirmation, { path: ["password_confirmation"], message: "Les mots de passe ne correspondent pas." });
type Values = z.infer<typeof schema>;
const input = "mt-1.5 h-11 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm outline-none focus:border-orange-400";
const fieldNames: (keyof Values)[] = ["full_name", "email", "password", "password_confirmation", "organization_name", "establishment_name"];

function apiErrorMessage(error: unknown) {
  if (!(error instanceof ApiError)) return "Le serveur est momentanément inaccessible. Vérifiez le réseau local et réessayez.";
  if (error.status === 409) return "Cette installation a déjà un propriétaire. Redirection vers la connexion…";
  if (error.payload && typeof error.payload === "object") {
    const detail = error.payload.detail;
    if (typeof detail === "string") return detail;
    const values = Object.entries(error.payload).flatMap(([field, value]) => {
      const messages = Array.isArray(value) ? value : [value];
      return messages.filter((message): message is string => typeof message === "string").map((message) => `${field}: ${message}`);
    });
    if (values.length) return values.join(" ");
  }
  return error.message;
}

export default function FirstInstallPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const status = useQuery({ queryKey: INITIAL_SETUP_STATUS_KEY, queryFn: ({ signal }) => api.initialSetupStatus(signal), retry: false, staleTime: 0, refetchOnMount: "always" });
  const [sessionError, setSessionError] = useState("");
  const [ownerCreated, setOwnerCreated] = useState(false);
  const { register, handleSubmit, setError, formState: { errors } } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { full_name: "", email: "", password: "", password_confirmation: "", organization_name: "", establishment_name: "" } });
  const create = useMutation({
    mutationFn: api.initialSetup,
    onSuccess: async () => {
      setOwnerCreated(true);
      try {
        const user = await api.me();
        queryClient.setQueryData(SESSION_KEY, user);
        queryClient.setQueryData(INITIAL_SETUP_STATUS_KEY, { initialized: true });
        router.replace("/dashboard");
      } catch {
        queryClient.setQueryData(INITIAL_SETUP_STATUS_KEY, { initialized: true });
        setSessionError("Le compte propriétaire a été créé. La session est ouverte, mais le profil n’a pas pu être chargé. Actualisez la page ou reconnectez-vous.");
        router.replace("/login");
      }
    },
    onError: (error) => {
      if (error instanceof ApiError && error.status === 409) {
        queryClient.setQueryData(INITIAL_SETUP_STATUS_KEY, { initialized: true });
        router.replace("/login");
        return;
      }
      if (error instanceof ApiError && error.payload && typeof error.payload === "object") {
        for (const field of fieldNames) {
          const message = error.payload[field];
          if (typeof message === "string") setError(field, { type: "server", message });
          else if (Array.isArray(message) && typeof message[0] === "string") setError(field, { type: "server", message: message[0] });
        }
      }
    },
  });

  useEffect(() => { if (status.data?.initialized && !ownerCreated) router.replace("/login"); }, [status.data?.initialized, ownerCreated, router]);

  if (ownerCreated) return sessionError ? <main className="grid min-h-screen place-items-center p-5"><ErrorState title="Compte propriétaire créé" detail={sessionError} action={<Link href="/login" className="rounded-xl border border-[var(--border)] px-4 py-2 text-sm">Aller à la connexion</Link>} /></main> : <LoadingState label="Compte créé. Ouverture de votre tableau de bord…" />;

  if (status.isLoading || status.isFetching || status.data?.initialized) return <LoadingState label={status.data?.initialized ? "Installation déjà configurée. Redirection vers la connexion…" : "Vérification de cette installation…"} />;
  if (status.isError || !status.data) return <main className="grid min-h-screen place-items-center p-5"><ErrorState title="État de l’installation indisponible" detail={apiErrorMessage(status.error)} action={<div className="flex gap-3"><Button variant="outline" onClick={() => status.refetch()}>Réessayer</Button><Link href="/login" className="rounded-xl px-4 py-2 text-sm underline">Connexion</Link></div>} /></main>;

  const submit = handleSubmit((values) => create.mutate(values));
  return <main className="min-h-screen bg-[var(--background)] px-4 py-8 sm:grid sm:place-items-center sm:p-6">
    <section className="mx-auto w-full max-w-2xl overflow-hidden rounded-3xl border border-[var(--border)] bg-[var(--surface)] shadow-soft">
      <div className="bg-[#17202b] px-6 py-7 text-white sm:px-9"><div className="flex items-center gap-3"><span className="grid size-10 place-items-center rounded-xl bg-orange-500"><Dumbbell className="size-5" /></span><span className="text-xl font-bold">Gym<span className="text-orange-400">Pilote</span></span></div><p className="mt-7 text-xs font-semibold uppercase tracking-[.18em] text-orange-300">Première installation</p><h1 className="mt-2 text-2xl font-semibold sm:text-3xl">Créer le compte propriétaire</h1><p className="mt-2 max-w-xl text-sm leading-6 text-slate-300">Ce formulaire ne s’affiche que tant qu’aucune organisation propriétaire n’existe dans cette installation.</p></div>
      <form onSubmit={submit} className="space-y-5 p-6 sm:p-9" noValidate>
        <div className="grid gap-4 sm:grid-cols-2"><Field label="Nom complet" error={errors.full_name?.message}><input {...register("full_name")} autoComplete="name" className={input} /></Field><Field label="Adresse e-mail" error={errors.email?.message}><input {...register("email")} type="email" autoComplete="email" className={input} /></Field></div>
        <div className="grid gap-4 sm:grid-cols-2"><Field label="Mot de passe" error={errors.password?.message}><input {...register("password")} type="password" autoComplete="new-password" className={input} /></Field><Field label="Confirmer le mot de passe" error={errors.password_confirmation?.message}><input {...register("password_confirmation")} type="password" autoComplete="new-password" className={input} /></Field></div>
        <div className="rounded-2xl border border-[var(--border)] p-4 sm:p-5"><h2 className="font-semibold">Organisation et première salle</h2><p className="mt-1 text-xs muted">Ces informations créent les espaces nécessaires à l’ouverture du tableau de bord. La devise initiale suit la configuration Django (XOF par défaut).</p><div className="mt-4 grid gap-4 sm:grid-cols-2"><Field label="Nom de l’organisation" error={errors.organization_name?.message}><input {...register("organization_name")} autoComplete="organization" className={input} /></Field><Field label="Nom de l’établissement" error={errors.establishment_name?.message}><input {...register("establishment_name")} className={input} /></Field></div></div>
        {create.isError && <p role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700 dark:border-red-900 dark:bg-red-950/30 dark:text-red-300">{apiErrorMessage(create.error)}</p>}
        {sessionError && <p role="alert" className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">{sessionError} <Link href="/login" className="font-semibold underline">Aller à la connexion</Link></p>}
        <div className="flex flex-col-reverse gap-3 border-t border-[var(--border)] pt-5 sm:flex-row sm:items-center sm:justify-between"><p className="flex items-center gap-2 text-xs muted"><ShieldCheck className="size-4 text-emerald-600" />Mot de passe validé par Django · session sécurisée</p><Button type="submit" disabled={create.isPending || Boolean(sessionError)}>{create.isPending && <LoaderCircle className="size-4 animate-spin" />}{create.isPending ? "Création et connexion…" : "Créer le propriétaire"}</Button></div>
        <p className="text-center text-sm muted">Déjà configuré ? <Link href="/login" className="font-medium text-orange-700 underline underline-offset-4">Se connecter</Link></p>
      </form>
    </section>
  </main>;
}

function Field({ label, error, children }: { label: string; error?: string; children: React.ReactNode }) { return <label className="block text-sm font-medium">{label}{children}{error && <span role="alert" className="mt-1 block text-xs text-red-600">{error}</span>}</label>; }
