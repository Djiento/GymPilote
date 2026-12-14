"use client";

import Image from "next/image";
import Link from "next/link";
import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Monitor, Moon, Sun } from "lucide-react";
import { PageHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import { Pagination } from "@/components/ui/pagination";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states";
import { useSession, SESSION_KEY } from "@/hooks/use-session";
import { settingsApi, type CommunicationChannel, type CommunicationSettings, type CommunicationTestInput, type EstablishmentSettings, type OrganizationSettings } from "@/lib/settings-api";
import { useTheme } from "next-themes";
import { NotificationAutomationAdmin } from "./notification-automation-admin";
import type { NotificationAdminSection } from "@/lib/settings-api";

type Section = "preferences" | "organization" | "establishments" | "branding" | "regional" | "notifications" | "security";
const sections: Array<[Section, string, string]> = [
  ["preferences", "Préférences", "/settings"],
  ["organization", "Organisation", "/settings/organization"],
  ["establishments", "Établissements", "/establishments"],
  ["branding", "Identité visuelle", "/settings/branding"],
  ["regional", "Régional", "/settings/regional"],
  ["notifications", "Notifications", "/settings/notifications"],
  ["security", "Mot de Passe et Session", "/settings/security"],
];
const inputClass = "mt-1 block h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm outline-none focus:border-orange-400";
const currencies = ["XOF", "XAF", "EUR", "USD", "GHS", "NGN"];
const notificationChannels = ["EMAIL", "SMS", "WHATSAPP"];
const emptyEstablishmentSettings: EstablishmentSettings = { display_name: "", logo: null, logo_url: null, primary_color: "#2563EB", secondary_color: "#111827", email: "", phone: "", address: "", city: "", country: "Bénin", currency: "XOF", timezone: "Africa/Porto-Novo", receipt_footer: "", allow_online_booking: true, is_active: true };

function SettingsFrame({ section, title, description, children }: { section: Section; title: string; description: string; children: React.ReactNode }) {
  return <div><PageHeader title={title} description={description} /><div className="grid items-start gap-5 lg:grid-cols-[220px_minmax(0,1fr)]"><nav className="panel flex gap-1 overflow-x-auto p-2 lg:flex-col" aria-label="Sections des paramètres">{sections.map(([key, label, href]) => <Link key={key} href={href} aria-current={section === key ? "page" : undefined} className={`whitespace-nowrap rounded-lg px-3 py-2.5 text-sm ${section === key ? "bg-orange-50 font-medium text-orange-700 dark:bg-orange-950/40 dark:text-orange-300" : "muted hover:bg-black/5 dark:hover:bg-white/5"}`}>{label}</Link>)}</nav><div className="min-w-0 space-y-5">{children}</div></div></div>;
}

function Panel({ title, description, children }: { title: string; description?: string; children: React.ReactNode }) {
  return <section className="panel p-5 sm:p-6"><h2 className="font-semibold">{title}</h2>{description && <p className="mt-1 text-sm muted">{description}</p>}<div className="mt-5">{children}</div></section>;
}

function Field({ label, name, value, onChange, type = "text", required = false, maxLength, placeholder, disabled = false }: { label: string; name: string; value: string; onChange: (value: string) => void; type?: string; required?: boolean; maxLength?: number; placeholder?: string; disabled?: boolean }) {
  return <label className="block text-sm font-medium">{label}<input className={inputClass} name={name} type={type} value={value} onChange={(event) => onChange(event.target.value)} required={required} maxLength={maxLength} placeholder={placeholder} disabled={disabled} /></label>;
}

function FormActions({ pending, label = "Enregistrer" }: { pending: boolean; label?: string }) {
  return <div className="flex justify-end"><Button type="submit" disabled={pending}>{pending ? "Enregistrement…" : label}</Button></div>;
}

function useRemoteDraft<T>(key: string, source: T): [T, (next: T | ((current: T) => T)) => void, () => void] {
  const [draft, setDraft] = useState<{ key: string; value: T } | null>(null);
  const value = draft?.key === key ? draft.value : source;
  const update = (next: T | ((current: T) => T)) => setDraft((current) => ({
    key,
    value: typeof next === "function" ? (next as (previous: T) => T)(current?.key === key ? current.value : source) : next,
  }));
  return [value, update, () => setDraft(null)];
}

function useActiveSettings() {
  const { user } = useSession();
  const site = user?.establishments.find((item) => item.id === user.active_establishment_id);
  const permitted = Boolean(site && (site.role === "OWNER" || site.permissions.includes("view_establishment")));
  const query = useQuery({ queryKey: ["settings", "establishment", site?.id], queryFn: ({ signal }) => settingsApi.establishmentSettings(site!.id, signal), enabled: Boolean(site && permitted) });
  const establishment = useQuery({ queryKey: ["settings", "establishment-record", site?.id], queryFn: ({ signal }) => settingsApi.establishment(site!.id, signal), enabled: Boolean(site && permitted) });
  return { user, site, permitted, query, establishment, canManage: Boolean(site && (site.role === "OWNER" || site.permissions.includes("manage_settings"))) };
}

function SettingsLoad({ loading, error, children }: { loading: boolean; error: boolean; children: React.ReactNode }) {
  if (loading) return <LoadingState label="Chargement des paramètres…" />;
  if (error) return <ErrorState title="Paramètres indisponibles" detail="Le serveur n’a pas pu charger cette configuration." />;
  return <>{children}</>;
}

export function OrganizationSettingsPage() {
  const { user } = useSession();
  const isOwner = user?.roles.includes("OWNER") ?? false;
  const queryClient = useQueryClient();
  const [organizationPage, setOrganizationPage] = useState(1);
  const organizations = useQuery({ queryKey: ["settings", "organizations", organizationPage], queryFn: ({ signal }) => settingsApi.organizations(organizationPage, signal), enabled: isOwner });
  const activeOrganizationId = user?.establishments.find((site) => site.id === user.active_establishment_id)?.organization_id;
  const [selectedOrganizationId, setSelectedOrganizationId] = useState("");
  const organizationId = organizations.data?.results.some((item) => item.id === selectedOrganizationId) ? selectedOrganizationId : organizations.data?.results.find((item) => item.id === activeOrganizationId)?.id ?? organizations.data?.results[0]?.id ?? "";
  const organization = useQuery({ queryKey: ["settings", "organization", organizationId], queryFn: ({ signal }) => settingsApi.organization(organizationId, signal), enabled: Boolean(isOwner && organizationId) });
  const settings = useQuery({ queryKey: ["settings", "organization-details", organizationId], queryFn: ({ signal }) => settingsApi.organizationSettings(organizationId, signal), enabled: Boolean(isOwner && organizationId) });
  const [name, setName, resetName] = useRemoteDraft(organizationId, organization.data?.name ?? "");
  const [details, setDetails, resetDetails] = useRemoteDraft<OrganizationSettings>(organizationId, settings.data ?? { legal_name: "", registration_number: "", tax_number: "", email: "", phone: "", website: "", address: "", city: "", country: "Bénin" });
  const save = useMutation({ mutationFn: async () => { await settingsApi.updateOrganization(organizationId, { name }); return settingsApi.updateOrganizationSettings(organizationId, details); }, onSuccess: async () => { toast.success("Informations de l’organisation enregistrées."); await queryClient.invalidateQueries({ queryKey: ["settings", "organization", organizationId] }); await queryClient.invalidateQueries({ queryKey: ["settings", "organization-details", organizationId] }); await queryClient.invalidateQueries({ queryKey: ["settings", "organizations"] }); await queryClient.invalidateQueries({ queryKey: SESSION_KEY }); resetName(); resetDetails(); }, onError: (error: Error) => toast.error(error.message) });
  const patch = (key: keyof OrganizationSettings, value: string) => setDetails((current) => ({ ...current, [key]: value }));
  const loading = organizations.isLoading || organization.isLoading || settings.isLoading;
  const error = organizations.isError || organization.isError || settings.isError;
  return <SettingsFrame section="organization" title="Organisation" description="Identité légale et coordonnées du propriétaire, séparées de chaque établissement.">
    {!isOwner ? <Panel title="Accès propriétaire requis"><p className="text-sm muted">Les coordonnées de l’organisation sont réservées au compte propriétaire.</p></Panel> : <SettingsLoad loading={loading} error={error}>{!organizations.data?.results.length ? <EmptyState title="Aucune organisation accessible" detail="Le compte propriétaire ne possède pas d’organisation active." /> : <Panel title="Informations de l’organisation" description="Les champs disponibles sont ceux enregistrés par GymPilote."><form className="space-y-4" onSubmit={(event) => { event.preventDefault(); save.mutate(); }}>
      {organizations.data.results.length > 1 && <label className="block text-sm font-medium">Organisation<select className={inputClass} value={organizationId} onChange={(event) => setSelectedOrganizationId(event.target.value)}>{organizations.data.results.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>}
      <Field label="Nom de l’organisation" name="name" value={name} onChange={setName} maxLength={180} required />
      <div className="grid gap-4 sm:grid-cols-2"><Field label="Raison sociale" name="legal_name" value={details.legal_name} onChange={(value) => patch("legal_name", value)} maxLength={180} /><Field label="Numéro d’immatriculation" name="registration_number" value={details.registration_number} onChange={(value) => patch("registration_number", value)} maxLength={100} /><Field label="Numéro fiscal" name="tax_number" value={details.tax_number} onChange={(value) => patch("tax_number", value)} maxLength={100} /><Field label="E-mail" name="email" type="email" value={details.email} onChange={(value) => patch("email", value)} /><Field label="Téléphone" name="phone" value={details.phone} onChange={(value) => patch("phone", value)} maxLength={30} /><Field label="Site web" name="website" type="url" value={details.website} onChange={(value) => patch("website", value)} /></div>
      <Field label="Adresse" name="address" value={details.address} onChange={(value) => patch("address", value)} /><div className="grid gap-4 sm:grid-cols-2"><Field label="Ville" name="city" value={details.city} onChange={(value) => patch("city", value)} maxLength={100} /><Field label="Pays" name="country" value={details.country} onChange={(value) => patch("country", value)} maxLength={100} /></div><FormActions pending={save.isPending} />{(organizations.data.count ?? 0) > 25 && <Pagination page={organizationPage} pageCount={Math.ceil(organizations.data.count / 25)} onPageChange={setOrganizationPage} />}
    </form></Panel>}</SettingsLoad>}
  </SettingsFrame>;
}

export function EstablishmentSettingsPage() {
  const { user, selectEstablishment } = useSession();
  const { site, permitted, query, establishment, canManage } = useActiveSettings();
  const queryClient = useQueryClient();
  const [sitePage, setSitePage] = useState(1);
  const establishments = useQuery({ queryKey: ["settings", "establishments-list", sitePage], queryFn: ({ signal }) => settingsApi.establishments({ page: sitePage }, signal), enabled: Boolean(user) });
  const [name, setName, resetName] = useRemoteDraft(site?.id ?? "", site?.name ?? "");
  const [form, setForm, resetForm] = useRemoteDraft(site?.id ?? "", query.data ?? emptyEstablishmentSettings);
  const canRename = Boolean(canManage && site && (site.role === "OWNER" || site.permissions.includes("manage_establishments")));
  const save = useMutation({ mutationFn: async () => { if (!site) throw new Error("Établissement indisponible."); if (canRename) await settingsApi.updateEstablishment(site.id, { name }); return settingsApi.updateEstablishmentSettings(site.id, { display_name: form.display_name, email: form.email, phone: form.phone, address: form.address, city: form.city, country: form.country, receipt_footer: form.receipt_footer, allow_online_booking: form.allow_online_booking }); }, onSuccess: async () => { toast.success("Paramètres de l’établissement enregistrés."); await queryClient.invalidateQueries({ queryKey: ["settings", "establishment", site?.id] }); await queryClient.invalidateQueries({ queryKey: ["settings", "establishment-record", site?.id] }); await queryClient.invalidateQueries({ queryKey: ["settings", "establishments-list"] }); await queryClient.invalidateQueries({ queryKey: SESSION_KEY }); resetName(); resetForm(); }, onError: (error: Error) => toast.error(error.message) });
  const statusChange = useMutation({ mutationFn: ({ id, active }: { id: string; active: boolean }) => settingsApi.setEstablishmentActive(id, active), onSuccess: async (result) => { toast.success(result.detail); await queryClient.invalidateQueries({ queryKey: ["settings", "establishments-list"] }); await queryClient.invalidateQueries({ queryKey: ["settings", "establishment-record"] }); await queryClient.invalidateQueries({ queryKey: SESSION_KEY }); }, onError: (error: Error) => toast.error(error.message) });
  const patch = (key: keyof EstablishmentSettings, value: string) => setForm((current) => ({ ...current, [key]: value }));
  const visibleSites = establishments.data?.results ?? [];
  return <SettingsFrame section="establishments" title="Établissements" description="Coordonnées et statut des établissements accessibles; chaque enregistrement reste isolé par Django.">
    <SettingsLoad loading={establishments.isLoading} error={establishments.isError}><Panel title="Établissements accessibles" description="La liste est paginée et provient du queryset Django autorisé. Le choix d’un établissement actif met à jour la session."><div className="grid gap-2 sm:grid-cols-2">{visibleSites.map((item) => { const access = user?.establishments.find((entry) => entry.id === item.id); const canManageSite = access?.role === "OWNER" || access?.permissions.includes("manage_settings"); return <div key={item.id} aria-current={item.id === site?.id ? "true" : undefined} className={`rounded-xl border p-3 ${item.id === site?.id ? "border-orange-400 bg-orange-50 dark:bg-orange-950/30" : "border-[var(--border)]"}`}><button type="button" onClick={() => selectEstablishment.mutate(item.id, { onSuccess: () => toast.success(`Établissement actif : ${item.name}`), onError: (error) => toast.error(error.message) })} disabled={selectEstablishment.isPending || save.isPending || statusChange.isPending || !item.is_active} className="block w-full text-left disabled:cursor-not-allowed disabled:opacity-60"><span className="block text-sm font-medium">{item.settings?.display_name || item.name}</span><span className="text-xs muted">{access?.organization_name ?? "Organisation accessible"} · {item.code} · {item.is_active ? "Actif" : "Inactif"}</span></button>{canManageSite && <button type="button" disabled={save.isPending || statusChange.isPending} onClick={() => { const active = !item.is_active; if (window.confirm(`${active ? "Réactiver" : "Désactiver"} l’établissement « ${item.name} » ?`)) statusChange.mutate({ id: item.id, active }); }} className="mt-2 text-xs font-medium text-orange-700 disabled:opacity-50 dark:text-orange-300">{item.is_active ? "Désactiver l’établissement" : "Réactiver l’établissement"}</button>}</div>; })}</div>{!visibleSites.length && <p className="text-sm muted">Aucun établissement visible avec les permissions du compte.</p>}{(establishments.data?.count ?? 0) > 25 && <Pagination page={sitePage} pageCount={Math.ceil((establishments.data?.count ?? 0) / 25)} onPageChange={setSitePage} />}</Panel></SettingsLoad>
    {!site || !permitted ? <Panel title="Aucun établissement actif consultable"><p className="text-sm muted">Choisissez un établissement visible ci-dessus ou demandez l’accès à un administrateur.</p></Panel> : <SettingsLoad loading={query.isLoading || establishment.isLoading} error={query.isError || establishment.isError}><Panel title={`Configuration · ${site.name}`} description={canManage ? "Les modifications s’appliquent à cet établissement uniquement." : "Consultation en lecture seule; la modification nécessite manage_settings."}><form className="space-y-4" onSubmit={(event) => { event.preventDefault(); save.mutate(); }}>
      {canRename ? <Field label="Nom de l’établissement" name="name" value={name} onChange={setName} maxLength={180} required /> : <p className="text-sm"><span className="muted">Nom :</span> {site.name} · {site.code}</p>}
      <Field label="Nom d’affichage" name="display_name" value={form.display_name} onChange={(value) => patch("display_name", value)} maxLength={180} disabled={!canManage} />
      <div className="grid gap-4 sm:grid-cols-2"><Field label="E-mail" name="email" type="email" value={form.email} onChange={(value) => patch("email", value)} disabled={!canManage} /><Field label="Téléphone" name="phone" value={form.phone} onChange={(value) => patch("phone", value)} maxLength={30} disabled={!canManage} /><Field label="Ville" name="city" value={form.city} onChange={(value) => patch("city", value)} maxLength={100} disabled={!canManage} /><Field label="Pays" name="country" value={form.country} onChange={(value) => patch("country", value)} maxLength={100} disabled={!canManage} /></div><label className="block text-sm font-medium">Adresse<textarea className={`${inputClass} h-24 py-2`} value={form.address} onChange={(event) => patch("address", event.target.value)} disabled={!canManage} /></label>
      <label className="block text-sm font-medium">Pied de page des reçus<textarea className={`${inputClass} h-20 py-2`} value={form.receipt_footer} onChange={(event) => patch("receipt_footer", event.target.value)} disabled={!canManage} /></label><label className="flex items-start gap-3 text-sm"><input type="checkbox" className="mt-1 size-4 accent-orange-600" checked={form.allow_online_booking} onChange={(event) => setForm((current) => ({ ...current, allow_online_booking: event.target.checked }))} disabled={!canManage} /><span>Autoriser les réservations en ligne <span className="block text-xs muted">Le backend conserve le réglage; l’espace de réservation client doit appliquer cette option.</span></span></label>
      <p className="text-xs muted">Code établissement : {site.code} · Statut : {establishment.data?.is_active ? "Actif" : "Inactif"}</p>{canManage && <FormActions pending={save.isPending} />}
    </form></Panel></SettingsLoad>}
  </SettingsFrame>;
}

export function BrandingSettingsPage() {
  const { site, permitted, query, canManage } = useActiveSettings();
  const queryClient = useQueryClient();
  const [form, setForm, resetForm] = useRemoteDraft(site?.id ?? "", query.data ?? emptyEstablishmentSettings);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const save = useMutation({ mutationFn: () => { if (!site) throw new Error("Établissement indisponible."); const body = new FormData(); body.set("primary_color", form.primary_color); body.set("secondary_color", form.secondary_color); if (file) body.set("logo", file); return settingsApi.updateEstablishmentSettings(site.id, body); }, onSuccess: async () => { setFile(null); setPreview(""); toast.success("Identité visuelle enregistrée."); await queryClient.invalidateQueries({ queryKey: ["settings", "establishment", site?.id] }); resetForm(); }, onError: (error: Error) => toast.error(error.message) });
  const clearLogo = useMutation({ mutationFn: () => { if (!site) throw new Error("Établissement indisponible."); return settingsApi.updateEstablishmentSettings(site.id, { logo: null }); }, onSuccess: async () => { setFile(null); setPreview(""); toast.success("Logo supprimé."); await queryClient.invalidateQueries({ queryKey: ["settings", "establishment", site?.id] }); resetForm(); }, onError: (error: Error) => toast.error(error.message) });
  const selectFile = (selected: File | undefined) => { if (!selected) { setFile(null); setPreview(""); return; } if (!["image/png", "image/jpeg", "image/webp"].includes(selected.type)) { toast.error("Choisissez une image PNG, JPEG ou WebP."); return; } if (selected.size > 2 * 1024 * 1024) { toast.error("Le logo ne peut pas dépasser 2 Mo."); return; } const reader = new FileReader(); reader.onload = () => setPreview(typeof reader.result === "string" ? reader.result : ""); reader.readAsDataURL(selected); setFile(selected); };
  const colorPatch = (key: "primary_color" | "secondary_color", value: string) => setForm((current) => current ? { ...current, [key]: value } : current);
  const imageUrl = preview || (file ? "" : form.logo_url ?? "");
  return <SettingsFrame section="branding" title="Identité visuelle" description="Le logo et les couleurs sont isolés sur l’établissement actif.">
    {!site || !permitted ? <Panel title="Aucun établissement accessible"><p className="text-sm muted">Sélectionnez un établissement pour consulter son identité visuelle.</p></Panel> : <SettingsLoad loading={query.isLoading || !form} error={query.isError}><Panel title="Aperçu du branding" description="Les images sont validées à 2 Mo maximum et doivent être PNG, JPEG ou WebP."><form className="space-y-5" onSubmit={(event) => { event.preventDefault(); save.mutate(); }}>
      <div className="flex flex-wrap items-center gap-4"><div className="relative grid size-20 place-items-center overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--surface)]" style={{ backgroundColor: form.primary_color }} aria-label="Aperçu du logo">{imageUrl ? <Image src={imageUrl} alt={`Logo de ${site.name}`} fill sizes="80px" unoptimized className="object-contain" /> : <span className="text-sm font-bold text-white">GP</span>}</div><div><p className="font-medium">{form.display_name || site.name}</p><p className="text-sm muted">Aperçu de la couleur principale et du logo.</p><label className="mt-2 inline-block cursor-pointer text-sm font-medium text-orange-700 dark:text-orange-300">Choisir un logo<input className="sr-only" type="file" accept="image/png,image/jpeg,image/webp" onChange={(event) => selectFile(event.target.files?.[0])} disabled={!canManage} /></label>{(form.logo_url || file) && canManage && <button type="button" className="ml-4 text-sm text-red-700 dark:text-red-300" onClick={() => { if (file) { setFile(null); setPreview(""); } else if (window.confirm("Supprimer le logo de cet établissement ?")) clearLogo.mutate(); }}>Supprimer le logo</button>}</div></div>
      <div className="grid gap-4 sm:grid-cols-2"><label className="block text-sm font-medium">Couleur principale<input type="color" value={form?.primary_color ?? "#2563EB"} onChange={(event) => colorPatch("primary_color", event.target.value)} disabled={!canManage} className="mt-1 block h-12 w-full cursor-pointer rounded-xl border border-[var(--border)] bg-[var(--surface)] p-1" /><span className="text-xs muted">{form?.primary_color}</span></label><label className="block text-sm font-medium">Couleur secondaire<input type="color" value={form?.secondary_color ?? "#111827"} onChange={(event) => colorPatch("secondary_color", event.target.value)} disabled={!canManage} className="mt-1 block h-12 w-full cursor-pointer rounded-xl border border-[var(--border)] bg-[var(--surface)] p-1" /><span className="text-xs muted">{form?.secondary_color}</span></label></div>
      {!canManage ? <p className="text-sm muted">La modification du branding nécessite la permission manage_settings.</p> : <FormActions pending={save.isPending || clearLogo.isPending} />}
    </form></Panel></SettingsLoad>}
  </SettingsFrame>;
}

export function RegionalSettingsPage() {
  const { site, permitted, query, canManage } = useActiveSettings();
  const queryClient = useQueryClient();
  const [regional, setRegional, resetRegional] = useRemoteDraft(site?.id ?? "", { currency: query.data?.currency ?? "XOF", timezone: query.data?.timezone ?? "Africa/Porto-Novo" });
  const save = useMutation({ mutationFn: () => { if (!site) throw new Error("Établissement indisponible."); return settingsApi.updateEstablishmentSettings(site.id, regional); }, onSuccess: async () => { toast.success("Paramètres régionaux enregistrés."); await queryClient.invalidateQueries({ queryKey: ["settings", "establishment", site?.id] }); resetRegional(); }, onError: (error: Error) => toast.error(error.message) });
  return <SettingsFrame section="regional" title="Paramètres régionaux" description="La devise et le fuseau s’appliquent aux nouvelles opérations de l’établissement.">
    {!site || !permitted ? <Panel title="Aucun établissement accessible"><p className="text-sm muted">Sélectionnez un établissement autorisé pour consulter ses paramètres régionaux.</p></Panel> : <SettingsLoad loading={query.isLoading} error={query.isError}><Panel title="Devise et fuseau horaire" description="Changer ces paramètres ne convertit ni ne modifie les transactions historiques."><form className="space-y-4" onSubmit={(event) => { event.preventDefault(); save.mutate(); }}><label className="block text-sm font-medium">Devise opérationnelle<select className={inputClass} value={regional.currency} onChange={(event) => setRegional((current) => ({ ...current, currency: event.target.value }))} disabled={!canManage}>{currencies.map((item) => <option key={item} value={item}>{item}</option>)}</select></label><Field label="Fuseau horaire IANA" name="timezone" value={regional.timezone} onChange={(timezone) => setRegional((current) => ({ ...current, timezone }))} placeholder="Africa/Porto-Novo" disabled={!canManage} /><p className="text-xs muted">Exemples : Africa/Porto-Novo, Africa/Accra, Africa/Lagos. Le serveur valide le nom du fuseau.</p>{canManage ? <FormActions pending={save.isPending} /> : <p className="text-sm muted">Lecture seule · permission manage_settings requise.</p>}</form><div className="mt-5 border-t border-[var(--border)] pt-4"><h3 className="text-sm font-medium">Formats de date, heure et nombres</h3><p className="mt-1 text-sm muted">Aucun réglage dédié n’existe côté serveur. L’interface conserve le format français actuel.</p></div></Panel></SettingsLoad>}
  </SettingsFrame>;
}

const communicationChannelLabels: Record<CommunicationChannel, string> = {
  EMAIL: "E-mail",
  SMS: "SMS",
  WHATSAPP: "WhatsApp",
};

const communicationStatusLabels: Record<CommunicationSettings["status"], string> = {
  NOT_CONFIGURED: "Non configuré",
  CONFIGURED: "Configuré · non testé",
  TEST_SUCCEEDED: "Test accepté par le fournisseur",
  ERROR: "Erreur au dernier test",
  DISABLED: "Désactivé",
};

function isTemplateComponents(value: unknown): value is Array<Record<string, unknown>> {
  return Array.isArray(value) && value.every((item) => typeof item === "object" && item !== null && !Array.isArray(item));
}

function CommunicationProviderCard({
  provider,
  canManage,
  saving,
  testing,
  onSave,
  onTest,
}: {
  provider: CommunicationSettings;
  canManage: boolean;
  saving: boolean;
  testing: boolean;
  onSave: (configuration: Record<string, string | number>, secret: string, clearSecret: boolean, isActive: boolean) => void;
  onTest: (input: CommunicationTestInput) => void;
}) {
  const [configuration, setConfiguration] = useState(provider.configuration);
  const [secret, setSecret] = useState("");
  const [clearSecret, setClearSecret] = useState(false);
  const [destination, setDestination] = useState("");
  const [message, setMessage] = useState("");
  const [subject, setSubject] = useState("Test de communication GymPilote");
  const [templateName, setTemplateName] = useState("");
  const [language, setLanguage] = useState("fr");
  const [templateComponents, setTemplateComponents] = useState("[]");

  const value = (key: string) => String(configuration[key] ?? "");
  const setValue = (key: string, next: string | number) => setConfiguration((current) => ({ ...current, [key]: next }));
  const submitConfiguration = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (provider.is_active && clearSecret && !window.confirm("Effacer les identifiants désactivera ce canal. Continuer ?")) return;
    onSave(configuration, secret, clearSecret, provider.is_active && !clearSecret);
  };
  const submitTest = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    let components: Array<Record<string, unknown>> = [];
    if (provider.channel === "WHATSAPP") {
      try {
        const parsed: unknown = JSON.parse(templateComponents);
        if (!isTemplateComponents(parsed)) throw new Error("invalid template components");
        components = parsed;
      } catch {
        toast.error("Les paramètres du modèle doivent être une liste JSON d'objets valide.");
        return;
      }
    }
    onTest({
      organization_id: provider.organization_id,
      channel: provider.channel,
      destination,
      ...(provider.channel === "EMAIL" ? { subject, message } : {}),
      ...(provider.channel === "SMS" ? { message } : {}),
      ...(provider.channel === "WHATSAPP" ? { template_name: templateName, language, components } : {}),
    });
  };
  const statusClass = provider.status === "ERROR"
    ? "text-red-700 dark:text-red-300"
    : provider.status === "TEST_SUCCEEDED"
      ? "text-green-700 dark:text-green-300"
      : "muted";

  return <Panel title={communicationChannelLabels[provider.channel]} description={`${provider.provider_name} · ${provider.adapter}`}>
    <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border)] p-3">
      <div>
        <p className={`text-sm font-medium ${statusClass}`}>{communicationStatusLabels[provider.status]}</p>
        <p className="mt-1 text-xs muted">{provider.secret_configured ? "Identifiants enregistrés" : "Aucun identifiant enregistré"}</p>
        {provider.last_test_at && <p className="mt-1 text-xs muted">Dernier test : {provider.last_test_at.replace("T", " ").slice(0, 16)} UTC</p>}
        {provider.last_test_message && <p className="mt-1 text-xs muted">{provider.last_test_message}{provider.last_test_reference ? ` Référence : ${provider.last_test_reference}` : ""}</p>}
      </div>
      {canManage && <Button
        type="button"
        variant="outline"
        disabled={saving || (!provider.is_active && !provider.is_configured)}
        onClick={() => {
          const nextActive = !provider.is_active;
          if (!nextActive && !window.confirm(`Désactiver le canal ${communicationChannelLabels[provider.channel]} ? Les futurs messages de ce canal ne seront plus envoyés.`)) return;
          onSave(configuration, "", false, nextActive);
        }}
      >{provider.is_active ? "Désactiver" : "Activer"}</Button>}
    </div>

    <form className="space-y-4" onSubmit={submitConfiguration}>
      {provider.channel === "EMAIL" && <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Serveur SMTP" name="smtp-host" value={value("host")} onChange={(next) => setValue("host", next)} placeholder="smtp.exemple.com" disabled={!canManage} required />
        <Field label="Port" name="smtp-port" type="number" value={value("port")} onChange={(next) => setValue("port", Number(next))} disabled={!canManage} required />
        <label className="block text-sm font-medium">Sécurité<select className={inputClass} value={value("security")} onChange={(event) => setValue("security", event.target.value)} disabled={!canManage}><option value="starttls">STARTTLS</option><option value="ssl">SSL/TLS</option><option value="none">Aucune (non recommandée)</option></select></label>
        <Field label="Nom d'expéditeur" name="smtp-from-name" value={value("from_name")} onChange={(next) => setValue("from_name", next)} disabled={!canManage} />
        <Field label="Adresse d'expédition" name="smtp-from-email" type="email" value={value("from_email")} onChange={(next) => setValue("from_email", next)} disabled={!canManage} required />
        <Field label="Nom d'utilisateur SMTP (facultatif)" name="smtp-username" value={value("username")} onChange={(next) => setValue("username", next)} disabled={!canManage} />
      </div>}
      {provider.channel === "SMS" && <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Identifiant du compte Twilio (Account SID)" name="twilio-account-sid" value={value("account_sid")} onChange={(next) => setValue("account_sid", next)} disabled={!canManage} required />
        <Field label="Numéro ou identifiant expéditeur" name="twilio-from-number" value={value("from_number")} onChange={(next) => setValue("from_number", next)} placeholder="+15005550006" disabled={!canManage} required />
      </div>}
      {provider.channel === "WHATSAPP" && <>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Identifiant du numéro WhatsApp Cloud API" name="whatsapp-phone-number-id" value={value("phone_number_id")} onChange={(next) => setValue("phone_number_id", next)} disabled={!canManage} required />
          <Field label="Version de l'API Meta" name="whatsapp-api-version" value={value("api_version")} onChange={(next) => setValue("api_version", next)} placeholder="v23.0" disabled={!canManage} required />
        </div>
        <p className="text-xs muted">Un compte WhatsApp Business et un modèle approuvé par Meta peuvent être requis. L&apos;envoi de test utilise le modèle fourni ci-dessous.</p>
      </>}
      <div>
        <Field label={provider.secret_configured ? "Secret (laisser vide pour le conserver)" : provider.channel === "EMAIL" ? "Mot de passe SMTP (facultatif sans authentification)" : provider.channel === "SMS" ? "Jeton d'authentification Twilio" : "Jeton d'accès WhatsApp"} name={`${provider.channel.toLowerCase()}-secret`} type="password" value={secret} onChange={setSecret} disabled={!canManage} placeholder={provider.secret_configured ? "Identifiants enregistrés" : "Saisir le secret"} />
        {provider.secret_configured && canManage && <label className="mt-2 flex items-center gap-2 text-xs muted"><input type="checkbox" checked={clearSecret} onChange={(event) => setClearSecret(event.target.checked)} />Effacer le secret enregistré</label>}
      </div>
      {canManage ? <div className="flex justify-end"><Button type="submit" disabled={saving}>{saving ? "Enregistrement…" : "Enregistrer la configuration"}</Button></div> : <p className="text-sm muted">Consultation en lecture seule · permission manage_notifications requise pour modifier ou tester.</p>}
    </form>

    <div className="mt-6 border-t border-[var(--border)] pt-5">
      <h3 className="text-sm font-semibold">Envoyer un message de test</h3>
      {provider.channel === "WHATSAPP" && <p className="mt-1 text-xs muted">Le test envoie un modèle approuvé, pas un message libre. En dehors de la fenêtre autorisée par WhatsApp, un modèle approuvé est requis.</p>}
      <form className="mt-3 space-y-3" onSubmit={submitTest}>
        <Field label={provider.channel === "EMAIL" ? "Adresse destinataire" : "Numéro destinataire au format international"} name={`${provider.channel.toLowerCase()}-test-recipient`} type={provider.channel === "EMAIL" ? "email" : "tel"} value={destination} onChange={setDestination} placeholder={provider.channel === "EMAIL" ? "vous@exemple.com" : "+229XXXXXXXX"} disabled={!canManage || !provider.is_configured || testing} required />
        {provider.channel === "EMAIL" && <Field label="Objet du test" name="email-test-subject" value={subject} onChange={setSubject} disabled={!canManage || testing} required />}
        {provider.channel === "WHATSAPP" && <><div className="grid gap-3 sm:grid-cols-2"><Field label="Nom exact du modèle approuvé" name="whatsapp-test-template" value={templateName} onChange={setTemplateName} disabled={!canManage || !provider.is_configured || testing} required /><Field label="Langue du modèle" name="whatsapp-test-language" value={language} onChange={setLanguage} disabled={!canManage || !provider.is_configured || testing} required /></div><label className="block text-sm font-medium">Paramètres du modèle (JSON, facultatif)<textarea className={`${inputClass} h-24 py-2 font-mono`} value={templateComponents} onChange={(event) => setTemplateComponents(event.target.value)} disabled={!canManage || !provider.is_configured || testing} /><span className="mt-1 block text-xs muted">Liste Meta « components », par exemple [] pour un modèle sans variable.</span></label></>}
        {provider.channel !== "WHATSAPP" && <label className="block text-sm font-medium">{provider.channel === "EMAIL" ? "Message de test" : "Contenu du SMS de test"}<textarea className={`${inputClass} h-24 py-2`} value={message} onChange={(event) => setMessage(event.target.value)} disabled={!canManage || !provider.is_configured || testing} required /></label>}
        {canManage && <div className="flex justify-end"><Button type="submit" variant="outline" disabled={!provider.is_configured || !destination || testing}>{testing ? "Envoi du test…" : "Envoyer le test"}</Button></div>}
      </form>
    </div>
  </Panel>;
}

export function NotificationSettingsPage() {
  const { user } = useSession();
  const queryClient = useQueryClient();
  const preferences = useQuery({ queryKey: ["settings", "notification-preferences"], queryFn: ({ signal }) => settingsApi.notificationPreferences(signal) });
  const canViewProviders = Boolean(user?.roles.includes("OWNER") || user?.permissions.includes("view_notifications"));
  const canManageProviders = Boolean(user?.roles.includes("OWNER") || user?.permissions.includes("manage_notifications"));
  const providers = useQuery({ queryKey: ["settings", "communication-settings"], queryFn: ({ signal }) => settingsApi.communicationSettings(signal), enabled: canViewProviders });
  const [selectedOrganizationId, setSelectedOrganizationId] = useState("");
  const [adminSection, setAdminSection] = useState<NotificationAdminSection>("providers");
  const channels = useMemo(() => [...new Set([...notificationChannels, ...(preferences.data?.results.map((item) => item.channel) ?? [])])], [preferences.data]);
  const change = useMutation({ mutationFn: async ({ channel, enabled, id }: { channel: string; enabled: boolean; id?: string }) => id ? settingsApi.updateNotificationPreference(id, { enabled }) : settingsApi.createNotificationPreference({ channel, enabled }), onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: ["settings", "notification-preferences"] }); toast.success("Préférence personnelle enregistrée."); }, onError: (error: Error) => toast.error(error.message) });
  const saveProvider = useMutation({
    mutationFn: (input: { organization_id: string; channel: CommunicationChannel; configuration: Record<string, string | number>; is_active: boolean; secret?: string; clear_secret?: boolean }) => settingsApi.saveCommunicationSettings(input),
    onSuccess: async () => {
      toast.success("Configuration du fournisseur enregistrée.");
      await queryClient.invalidateQueries({ queryKey: ["settings", "communication-settings"] });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const testProvider = useMutation({
    mutationFn: (input: CommunicationTestInput) => settingsApi.testCommunication(input),
    onSuccess: async (result) => {
      if (result.last_test_status === "ACCEPTED") toast.success(result.last_test_message);
      else toast.error(result.last_test_message || "Le test du fournisseur a échoué.");
      await queryClient.invalidateQueries({ queryKey: ["settings", "communication-settings"] });
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const providerRecords = providers.data?.results ?? [];
  const organizationOptions = new Map<string, { id: string; name: string; can_manage: boolean }>();
  for (const record of providerRecords) organizationOptions.set(record.organization_id, {
    id: record.organization_id,
    name: record.organization_name,
    can_manage: record.can_manage,
  });
  const organizations = [...organizationOptions.values()];
  const activeOrganizationId = user?.establishments.find((item) => item.id === user.active_establishment_id)?.organization_id;
  const organizationId = organizations.some((item) => item.id === selectedOrganizationId)
    ? selectedOrganizationId
    : organizations.find((item) => item.id === activeOrganizationId)?.id ?? organizations[0]?.id ?? "";
  const organizationProviders = providerRecords.filter((provider) => provider.organization_id === organizationId);
  return <SettingsFrame section="notifications" title="Préférences et fournisseurs de notifications" description="Préférences du compte et configuration des communications partagée par organisation.">
    <div className="mb-4 flex gap-2 overflow-x-auto border-b border-[var(--border)]" role="tablist" aria-label="Sections des notifications">
      {([
        ["providers", "Fournisseurs"],
        ["templates", "Modèles"],
        ["automations", "Automatisations"],
        ["establishments", "Établissements"],
        ["history", "Historique"],
      ] as const).map(([key, label]) => <button
        key={key}
        type="button"
        role="tab"
        aria-selected={adminSection === key}
        onClick={() => setAdminSection(key)}
        className={`whitespace-nowrap border-b-2 px-4 py-3 text-sm ${adminSection === key ? "border-orange-500 font-semibold text-orange-700" : "border-transparent muted"}`}
      >{label}</button>)}
    </div>
    {adminSection === "providers" ? <>
      <SettingsLoad loading={preferences.isLoading} error={preferences.isError}>
        <Panel title="Préférences personnelles" description="Ces préférences concernent le compte connecté, pas les clients de la salle.">
          <div className="divide-y divide-[var(--border)]">{channels.map((channel) => {
            const item = preferences.data?.results.find((preference) => preference.channel === channel);
            const enabled = item?.enabled ?? true;
            return <label key={channel} className="flex cursor-pointer items-center justify-between gap-4 py-4">
              <span><span className="block text-sm font-medium">{channel}</span><span className="text-xs muted">{item ? "Préférence enregistrée" : "Valeur par défaut du modèle"}</span></span>
              <input aria-label={`Notifications ${channel}`} type="checkbox" checked={enabled} disabled={change.isPending} onChange={(event) => change.mutate({ channel, enabled: event.target.checked, id: item?.id })} className="size-5 accent-orange-600" />
            </label>;
          })}</div>
        </Panel>
      </SettingsLoad>
      {canViewProviders && <SettingsLoad loading={providers.isLoading} error={providers.isError}>
        {!organizations.length ? <Panel title="Fournisseurs de communication"><p className="text-sm muted">Aucune organisation accessible avec la permission view_notifications.</p></Panel> : <>
          {organizations.length > 1 && <Panel title="Organisation"><label className="block text-sm font-medium">Configuration partagée par organisation<select className={inputClass} value={organizationId} onChange={(event) => setSelectedOrganizationId(event.target.value)}>{organizations.map((organization) => <option key={organization.id} value={organization.id}>{organization.name}</option>)}</select></label></Panel>}
          <div className="space-y-5">{organizationProviders.map((provider) => <CommunicationProviderCard
            key={`${provider.organization_id}-${provider.channel}`}
            provider={provider}
            canManage={canManageProviders && provider.can_manage}
            saving={saveProvider.isPending}
            testing={testProvider.isPending}
            onSave={(configuration, secret, clearSecret, isActive) => saveProvider.mutate({
              organization_id: provider.organization_id,
              channel: provider.channel,
              configuration,
              is_active: isActive,
              ...(secret ? { secret } : {}),
              ...(clearSecret ? { clear_secret: true } : {}),
            })}
            onTest={(input) => testProvider.mutate(input)}
          />)}</div>
        </>}
      </SettingsLoad>}
    </> : <NotificationAutomationAdmin
      section={adminSection}
      organizationId={organizationId}
      organizations={organizations}
    />}
  </SettingsFrame>;
}

export function SecuritySettingsPage() {
  const { user, logout } = useSession();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const change = useMutation({ mutationFn: () => settingsApi.changePassword({ current_password: currentPassword, new_password: newPassword }), onSuccess: (result) => { toast.success(result.detail); setCurrentPassword(""); setNewPassword(""); setConfirmation(""); }, onError: (error: Error) => toast.error(error.message) });
  return <SettingsFrame section="security" title="Sécurité" description="Gestion du mot de passe et de la session.">
    <Panel title="Modifier le mot de passe"><form className="space-y-4" onSubmit={(event) => { event.preventDefault(); if (newPassword !== confirmation) { toast.error("Les deux nouveaux mots de passe ne correspondent pas."); return; } change.mutate(); }}><Field label="Mot de passe actuel" name="current_password" type="password" value={currentPassword} onChange={setCurrentPassword} required /><Field label="Nouveau mot de passe" name="new_password" type="password" value={newPassword} onChange={setNewPassword} required /><Field label="Confirmer le nouveau mot de passe" name="confirmation" type="password" value={confirmation} onChange={setConfirmation} required /><FormActions pending={change.isPending} label="Modifier le mot de passe" /></form></Panel>
    <Panel title="Session et compte"><dl className="grid gap-3 text-sm sm:grid-cols-2"><div><dt className="muted">Compte</dt><dd>{user?.email}</dd></div><div><dt className="muted">Dernière connexion enregistrée</dt><dd>{user?.last_login ? new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium", timeStyle: "short" }).format(new Date(user.last_login)) : "Non disponible"}</dd></div></dl><p className="mt-3 text-xs muted">L’API ne fournit pas de liste des sessions ouvertes ni de révocation globale.</p><Button variant="outline" className="mt-4" disabled={logout.isPending} onClick={() => logout.mutate()}>{logout.isPending ? "Déconnexion…" : "Se déconnecter"}</Button></Panel>
  </SettingsFrame>;
}

export function PersonalPreferencesPage() {
  const { user } = useSession();
  const { theme, setTheme } = useTheme();
  const queryClient = useQueryClient();
  const [profile, setProfile, resetProfile] = useRemoteDraft(user?.id ?? "", {
    first_name: user?.first_name ?? "",
    last_name: user?.last_name ?? "",
    phone: user?.phone ?? "",
    default_establishment: user?.default_establishment_id ?? "",
  });
  const save = useMutation({
    mutationFn: () => {
      if (!user) throw new Error("Compte indisponible.");
      return settingsApi.updateAccount(user.id, {
        first_name: profile.first_name,
        last_name: profile.last_name,
        phone: profile.phone,
        default_establishment: profile.default_establishment || null,
      });
    },
    onSuccess: async () => {
      toast.success("Profil personnel mis à jour.");
      await queryClient.invalidateQueries({ queryKey: SESSION_KEY });
      resetProfile();
    },
    onError: (error: Error) => toast.error(error.message),
  });
  const themes = [{ value: "light", label: "Clair", icon: Sun }, { value: "dark", label: "Sombre", icon: Moon }, { value: "system", label: "Système", icon: Monitor }];
  return <SettingsFrame section="preferences" title="Préférences personnelles" description="Les préférences d’apparence et de profil sont propres à cet utilisateur ou à cet appareil.">
    <Panel title="Apparence" description="Le thème existant next-themes reste stocké selon la préférence navigateur de cet appareil."><div className="grid gap-3 sm:grid-cols-3">{themes.map(({ value, label, icon: Icon }) => <button key={value} type="button" onClick={() => setTheme(value)} aria-pressed={theme === value} className={`flex items-center gap-3 rounded-xl border p-4 text-sm transition-colors ${theme === value ? "border-orange-400 bg-orange-50 text-orange-800 dark:bg-orange-950/30 dark:text-orange-200" : "border-[var(--border)] hover:border-orange-300"}`}><Icon className="size-5" />{label}</button>)}</div></Panel>
    <Panel title="Mon profil" description="Les champs personnels sont enregistrés sur le compte connecté."><form className="space-y-4" onSubmit={(event) => { event.preventDefault(); save.mutate(); }}><div className="grid gap-4 sm:grid-cols-2"><Field label="Prénom" name="first_name" value={profile.first_name} onChange={(first_name) => setProfile((current) => ({ ...current, first_name }))} maxLength={150} /><Field label="Nom" name="last_name" value={profile.last_name} onChange={(last_name) => setProfile((current) => ({ ...current, last_name }))} maxLength={150} /><Field label="Téléphone" name="phone" value={profile.phone} onChange={(phone) => setProfile((current) => ({ ...current, phone }))} maxLength={30} /></div><FormActions pending={save.isPending} /></form></Panel>
    <Panel title="Établissement de travail" description="La préférence est enregistrée côté serveur et validée à chaque connexion.">
      <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); save.mutate(); }}>
        <label className="block text-sm font-medium">Établissement par défaut
          <select className={inputClass} value={profile.default_establishment} onChange={(event) => setProfile((current) => ({ ...current, default_establishment: event.target.value }))}>
            <option value="">Sélection automatique</option>
            {user?.establishments.map((establishment) => <option key={establishment.id} value={establishment.id}>{establishment.name}</option>)}
          </select>
        </label>
        <p className="text-xs muted">Si cette préférence devient inaccessible, GymPilote ignorera le choix et sélectionnera automatiquement un établissement valide.</p>
        <FormActions pending={save.isPending} />
      </form>
    </Panel>
    <Panel title="Formats et langue"><p className="text-sm muted">Le frontend utilise actuellement le français et aucun format régional personnalisable n’est enregistré côté serveur.</p></Panel>
  </SettingsFrame>;
}
