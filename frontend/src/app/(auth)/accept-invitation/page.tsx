"use client";

import { Suspense, useState } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import { toast } from "sonner";
import { ApiError, api } from "@/lib/api";

function AcceptInvitationForm() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const token = searchParams.get("token") ?? "";
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError("");
    if (!token) {
      setError("Le lien d’invitation est incomplet.");
      return;
    }
    if (password.length < 1) {
      setError("Choisissez un mot de passe.");
      return;
    }
    if (password !== confirmation) {
      setError("Les deux mots de passe ne correspondent pas.");
      return;
    }
    setPending(true);
    try {
      await api.acceptInvitation(token, password);
      toast.success("Invitation acceptée. Connectez-vous avec votre adresse e-mail.");
      router.replace("/login");
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Impossible d’accepter l’invitation.");
    } finally {
      setPending(false);
    }
  };

  return (
    <main className="grid min-h-screen place-items-center px-4">
      <section className="panel w-full max-w-md p-6">
        <h1 className="text-2xl font-semibold">Créer votre mot de passe</h1>
        <p className="mt-2 text-sm muted">Votre lien d’invitation doit être valide et n’a pas encore été utilisé.</p>
        <form className="mt-5 space-y-4" onSubmit={submit}>
          <label className="block text-sm font-medium">Nouveau mot de passe
            <input type="password" autoComplete="new-password" required className="mt-1 h-11 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={password} onChange={(event) => setPassword(event.target.value)} />
          </label>
          <label className="block text-sm font-medium">Confirmer le mot de passe
            <input type="password" autoComplete="new-password" required className="mt-1 h-11 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" value={confirmation} onChange={(event) => setConfirmation(event.target.value)} />
          </label>
          {error && <p role="alert" className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
          <button type="submit" disabled={pending} className="button-primary h-11 w-full rounded-xl text-sm font-semibold disabled:opacity-60">{pending ? "Validation…" : "Accepter l’invitation"}</button>
        </form>
      </section>
    </main>
  );
}

export default function AcceptInvitationPage() {
  return <Suspense fallback={<main className="grid min-h-screen place-items-center text-sm muted">Chargement…</main>}><AcceptInvitationForm /></Suspense>;
}
