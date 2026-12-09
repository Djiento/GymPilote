"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { useSession } from "@/hooks/use-session";
import type { ClientRecord } from "@/types/domain";

const schema = z.object({
  first_name: z.string().trim().min(1, "Le prénom est obligatoire."),
  last_name: z.string().trim().min(1, "Le nom est obligatoire."),
  phone: z.string().trim().min(1, "Le téléphone est obligatoire."),
  secondary_phone: z.string(),
  email: z.union([z.email("Adresse e-mail invalide."), z.literal("")]),
  birth_date: z.string(),
  sex: z.enum(["", "FEMALE", "MALE", "OTHER", "UNSPECIFIED"]),
  address: z.string(), city: z.string(), country: z.string(), profession: z.string(),
  internal_notes: z.string(), establishment_ids: z.array(z.string()),
});
type Values = z.infer<typeof schema>;
const inputClass = "mt-1.5 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm outline-none focus:border-orange-400";

export function ClientForm({ client, onSubmit, onCancel, pending, error }: { client?: ClientRecord; onSubmit: (body: FormData | Record<string, unknown>) => void; onCancel: () => void; pending: boolean; error?: string }) {
  const { user } = useSession();
  const [photo, setPhoto] = useState<File | null>(null);
  const [establishmentError, setEstablishmentError] = useState("");
  const manageableSites = user?.roles.includes("OWNER") ? user.establishments : user?.establishments.filter((site) => site.permissions.includes("add_client")) ?? [];
  const defaultSite = user?.active_establishment_id ?? manageableSites[0]?.id ?? "";
  const canEditSensitive = Boolean(user?.roles.includes("OWNER") || user?.permissions.includes("view_sensitive_client_data"));
  const { register, handleSubmit, reset, formState: { errors } } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { first_name: "", last_name: "", phone: "", secondary_phone: "", email: "", birth_date: "", sex: "", address: "", city: "", country: "Bénin", profession: "", internal_notes: "", establishment_ids: defaultSite ? [defaultSite] : [] } });
  useEffect(() => {
    if (!client) return;
    reset({ first_name: client.first_name, last_name: client.last_name, phone: client.phone, secondary_phone: client.secondary_phone ?? "", email: client.email ?? "", birth_date: client.birth_date ?? "", sex: client.sex || "", address: client.address ?? "", city: client.city ?? "", country: client.country ?? "Bénin", profession: client.profession ?? "", internal_notes: client.internal_notes ?? "", establishment_ids: client.establishments.filter((item) => item.is_active).map((item) => item.establishment_id) });
  }, [client, reset]);

  const submit = (values: Values) => {
    if (!client && values.establishment_ids.length === 0) { setEstablishmentError("Sélectionnez au moins un établissement."); return; }
    setEstablishmentError("");
    const body: Record<string, unknown> = { ...values };
    if (!values.birth_date) delete body.birth_date;
    if (!canEditSensitive) delete body.internal_notes;
    if (client) delete body.establishment_ids;
    if (photo) {
      const form = new FormData();
      for (const [key, value] of Object.entries(body)) {
        if (Array.isArray(value)) value.forEach((item) => form.append(key, item));
        else form.append(key, String(value));
      }
      form.append("profile_photo", photo);
      onSubmit(form);
    } else onSubmit(body);
  };

  return <form onSubmit={handleSubmit(submit)} className="space-y-4" noValidate>
    <div className="grid gap-4 sm:grid-cols-2"><label className="text-sm font-medium">Prénom<input className={inputClass} autoComplete="given-name" {...register("first_name")} />{errors.first_name && <span className="mt-1 block text-xs text-red-600">{errors.first_name.message}</span>}</label><label className="text-sm font-medium">Nom<input className={inputClass} autoComplete="family-name" {...register("last_name")} />{errors.last_name && <span className="mt-1 block text-xs text-red-600">{errors.last_name.message}</span>}</label></div>
    <div className="grid gap-4 sm:grid-cols-2"><label className="text-sm font-medium">Téléphone<input className={inputClass} type="tel" autoComplete="tel" {...register("phone")} />{errors.phone && <span className="mt-1 block text-xs text-red-600">{errors.phone.message}</span>}</label><label className="text-sm font-medium">Téléphone secondaire<input className={inputClass} type="tel" {...register("secondary_phone")} /></label></div>
    <div className="grid gap-4 sm:grid-cols-2"><label className="text-sm font-medium">E-mail<input className={inputClass} type="email" autoComplete="email" {...register("email")} />{errors.email && <span className="mt-1 block text-xs text-red-600">{errors.email.message}</span>}</label><label className="text-sm font-medium">Date de naissance<input className={inputClass} type="date" {...register("birth_date")} /></label></div>
    <div className="grid gap-4 sm:grid-cols-2"><label className="text-sm font-medium">Sexe<select className={inputClass} {...register("sex")}><option value="">Non précisé</option><option value="FEMALE">Femme</option><option value="MALE">Homme</option><option value="OTHER">Autre</option><option value="UNSPECIFIED">Non précisé</option></select></label><label className="text-sm font-medium">Profession<input className={inputClass} {...register("profession")} /></label></div>
    <div className="grid gap-4 sm:grid-cols-2"><label className="text-sm font-medium">Ville<input className={inputClass} {...register("city")} /></label><label className="text-sm font-medium">Pays<input className={inputClass} {...register("country")} /></label></div>
    <label className="block text-sm font-medium">Adresse<textarea className={`${inputClass} min-h-20 py-2`} {...register("address")} /></label>
    {!client && <fieldset><legend className="text-sm font-medium">Établissement de rattachement</legend><div className="mt-2 flex flex-wrap gap-3">{manageableSites.map((site) => <label key={site.id} className="flex items-center gap-2 text-sm"><input type="checkbox" value={site.id} {...register("establishment_ids")} />{site.name}</label>)}</div>{establishmentError && <p className="mt-1 text-xs text-red-600">{establishmentError}</p>}{manageableSites.length === 0 && <p className="mt-1 text-xs text-red-600">Aucun établissement autorisé pour créer un client.</p>}</fieldset>}
    {canEditSensitive && <label className="block text-sm font-medium">Notes internes<textarea className={`${inputClass} min-h-20 py-2`} {...register("internal_notes")} /></label>}
    <label className="block text-sm font-medium">Photo du client<input className={`${inputClass} py-2`} type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => setPhoto(event.target.files?.[0] ?? null)} /><span className="mt-1 block text-xs muted">JPEG, PNG ou WebP; le backend valide le format et la taille.</span></label>
    {error && <p role="alert" className="rounded-xl bg-red-50 p-3 text-sm text-red-700 dark:bg-red-950/30 dark:text-red-300">{error}</p>}
    <div className="flex justify-end gap-2 border-t border-[var(--border)] pt-4"><Button type="button" variant="outline" onClick={onCancel}>Annuler</Button><Button type="submit" disabled={pending}>{pending ? "Enregistrement…" : client ? "Enregistrer" : "Créer le dossier"}</Button></div>
  </form>;
}
