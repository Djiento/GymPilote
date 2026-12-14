"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ApiError } from "@/lib/api";
import {
  settingsApi,
  type CommunicationChannel,
  type MessageTemplateInput,
  type NotificationAdminSection,
  type NotificationAutomationRule,
  type NotificationDeliveryRecord,
  type NotificationEstablishmentSettings,
  type NotificationEventType,
} from "@/lib/settings-api";
import { useSession } from "@/hooks/use-session";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states";

type AdminSection = Exclude<NotificationAdminSection, "providers">;
type OrganizationOption = { id: string; name: string; can_manage: boolean };
type TemplateDraft = Omit<MessageTemplateInput, "organization_id" | "event_type"> & { event_type: NotificationEventType };

const eventLabels: Record<NotificationEventType, string> = {
  SUBSCRIPTION_EXPIRING: "Abonnement : expiration à venir",
  SUBSCRIPTION_EXPIRED: "Abonnement expiré",
  SUBSCRIPTION_RENEWED: "Abonnement renouvelé",
  PAYMENT_CONFIRMED: "Paiement confirmé",
  PAYMENT_FAILED: "Paiement échoué",
  BOOKING_CONFIRMED: "Réservation confirmée",
  BOOKING_CANCELLED: "Réservation annulée",
  BOOKING_MODIFIED: "Réservation modifiée",
  BOOKING_REMINDER: "Rappel de séance",
};
const eventTypes = Object.keys(eventLabels) as NotificationEventType[];
const channels: CommunicationChannel[] = ["EMAIL", "SMS", "WHATSAPP"];
const inputClass = "mt-1 h-10 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3 text-sm";
const textAreaClass = "mt-1 min-h-24 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3 text-sm";
const emptyTemplate = (): TemplateDraft => ({
  channel: "EMAIL",
  code: "",
  event_type: "SUBSCRIPTION_EXPIRING",
  subject: "",
  body: "",
  subject_fr: "",
  body_fr: "",
  subject_en: "",
  body_en: "",
  whatsapp_template_fr: "",
  whatsapp_template_en: "",
  is_active: true,
});

function errorMessage(error: unknown) {
  return error instanceof ApiError || error instanceof Error ? error.message : "Une erreur inattendue est survenue.";
}

function eventLabel(event: NotificationEventType | "") {
  return event ? eventLabels[event] : "Sans événement";
}

function Panel({ title, children, description }: { title: string; children: React.ReactNode; description?: string }) {
  return <section className="panel min-w-0 p-4 sm:p-5"><h2 className="font-semibold">{title}</h2>{description && <p className="mt-1 text-sm muted">{description}</p>}<div className="mt-4">{children}</div></section>;
}

function SelectField({ label, value, onChange, children, disabled = false }: { label: string; value: string; onChange: (value: string) => void; children: React.ReactNode; disabled?: boolean }) {
  return <label className="block text-sm font-medium">{label}<select className={inputClass} value={value} onChange={event => onChange(event.target.value)} disabled={disabled}>{children}</select></label>;
}

function Field({ label, value, onChange, multiline = false, disabled = false, required = false }: { label: string; value: string; onChange: (value: string) => void; multiline?: boolean; disabled?: boolean; required?: boolean }) {
  return <label className="block text-sm font-medium">{label}{multiline
    ? <textarea className={textAreaClass} value={value} onChange={event => onChange(event.target.value)} disabled={disabled} required={required} />
    : <input className={inputClass} value={value} onChange={event => onChange(event.target.value)} disabled={disabled} required={required} />}</label>;
}

function TemplateEditor({ organizationId, canManage }: { organizationId: string; canManage: boolean }) {
  const queryClient = useQueryClient();
  const [selectedId, setSelectedId] = useState("");
  const [draft, setDraft] = useState<TemplateDraft>(emptyTemplate);
  const [preview, setPreview] = useState<{ fr: { subject: string; body: string }; en: { subject: string; body: string }; is_delivery: false } | null>(null);
  const templates = useQuery({
    queryKey: ["settings", "notification-templates", organizationId],
    queryFn: ({ signal }) => settingsApi.notificationTemplates(organizationId, signal),
    enabled: Boolean(organizationId),
  });
  const invalidate = async () => queryClient.invalidateQueries({ queryKey: ["settings", "notification-templates", organizationId] });
  const save = useMutation({
    mutationFn: () => {
      const body: MessageTemplateInput = {
        ...draft,
        subject: draft.subject_fr,
        body: draft.body_fr,
        organization_id: organizationId,
      };
      return selectedId ? settingsApi.updateNotificationTemplate(selectedId, body) : settingsApi.createNotificationTemplate(body);
    },
    onSuccess: async () => {
      toast.success("Modèle enregistré.");
      setSelectedId("");
      setDraft(emptyTemplate());
      setPreview(null);
      await invalidate();
    },
    onError: error => toast.error(errorMessage(error)),
  });
  const remove = useMutation({
    mutationFn: (id: string) => settingsApi.deleteNotificationTemplate(id),
    onSuccess: async () => {
      toast.success("Modèle supprimé.");
      setSelectedId("");
      setDraft(emptyTemplate());
      setPreview(null);
      await invalidate();
    },
    onError: error => toast.error(errorMessage(error)),
  });
  const previewTemplate = useMutation({
    mutationFn: () => settingsApi.previewNotificationTemplate({
      organization_id: organizationId,
      event_type: draft.event_type,
      channel: draft.channel,
      subject_fr: draft.subject_fr,
      body_fr: draft.body_fr,
      subject_en: draft.subject_en,
      body_en: draft.body_en,
      whatsapp_template_fr: draft.whatsapp_template_fr,
      whatsapp_template_en: draft.whatsapp_template_en,
    }),
    onSuccess: result => setPreview(result),
    onError: error => toast.error(errorMessage(error)),
  });
  const update = (values: Partial<TemplateDraft>) => {
    setDraft(current => ({ ...current, ...values }));
    setPreview(null);
  };
  const records = templates.data?.results ?? [];
  const busy = save.isPending || remove.isPending || previewTemplate.isPending;
  const editable = canManage && Boolean(organizationId);
  return <div className="space-y-5">
    <Panel title="Modèles enregistrés" description="Les modèles sont propres à l’organisation. Les deux langues sont rendues séparément selon la préférence du client.">
      {!organizationId ? <EmptyState title="Aucune organisation accessible" detail="La permission view_notifications est nécessaire pour consulter les modèles." />
        : templates.isLoading ? <LoadingState label="Chargement des modèles…" />
          : templates.isError ? <ErrorState title="Modèles indisponibles" detail={errorMessage(templates.error)} />
            : records.length ? <div className="divide-y divide-[var(--border)]">{records.map(item => <div key={item.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div><p className="font-medium">{item.code}</p><p className="text-xs muted">{item.channel} · {eventLabel(item.event_type)} · {item.is_active ? "Actif" : "Désactivé"}</p></div>
              <Button type="button" variant="outline" disabled={!editable} onClick={() => { setSelectedId(item.id); setDraft({ ...item, event_type: item.event_type || "SUBSCRIPTION_EXPIRING" }); setPreview(null); }}>Modifier</Button>
            </div>)}</div>
              : <EmptyState title="Aucun modèle" detail="Créez un modèle bilingue avant de configurer une règle d’automatisation." />}
    </Panel>
    <Panel title={selectedId ? "Modifier le modèle" : "Créer un modèle"} description="Les variables doivent être autorisées pour l’événement choisi. La prévisualisation utilise uniquement des données d’exemple.">
      {!organizationId ? <p className="text-sm muted">Aucune organisation sélectionnée.</p> : <form className="space-y-4" onSubmit={event => { event.preventDefault(); save.mutate(); }}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Code du modèle" value={draft.code} onChange={value => update({ code: value })} disabled={!editable || busy} required />
          <SelectField label="Canal" value={draft.channel} onChange={value => update({ channel: value as CommunicationChannel })} disabled={!editable || busy}>
            {channels.map(channel => <option key={channel} value={channel}>{channel}</option>)}
          </SelectField>
          <SelectField label="Événement" value={draft.event_type} onChange={value => update({ event_type: value as NotificationEventType })} disabled={!editable || busy}>
            {eventTypes.map(type => <option key={type} value={type}>{eventLabels[type]}</option>)}
          </SelectField>
          {draft.channel === "EMAIL" && <>
            <Field label="Objet en français" value={draft.subject_fr} onChange={value => update({ subject_fr: value })} disabled={!editable || busy} required />
            <Field label="Subject in English" value={draft.subject_en} onChange={value => update({ subject_en: value })} disabled={!editable || busy} required />
          </>}
          {draft.channel === "WHATSAPP" && <>
            <Field label="Nom du modèle Meta approuvé (fr)" value={draft.whatsapp_template_fr} onChange={value => update({ whatsapp_template_fr: value })} disabled={!editable || busy} required />
            <Field label="Approved Meta template name (en)" value={draft.whatsapp_template_en} onChange={value => update({ whatsapp_template_en: value })} disabled={!editable || busy} required />
          </>}
          <div className="sm:col-span-2"><Field label="Message en français" value={draft.body_fr} onChange={value => update({ body_fr: value })} multiline disabled={!editable || busy} required /></div>
          <div className="sm:col-span-2"><Field label="Message in English" value={draft.body_en} onChange={value => update({ body_en: value })} multiline disabled={!editable || busy} required /></div>
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={draft.is_active} onChange={event => update({ is_active: event.target.checked })} disabled={!editable || busy} className="size-4 accent-orange-600" />Modèle actif</label>
        <p className="text-xs muted">Variables disponibles pour cet événement : {"{{client_name}}"}, {"{{gym_name}}"}, {"{{establishment_name}}"}, {"{{subscription_name}}"}, {"{{subscription_end_date}}"}, {"{{days_remaining}}"}, {"{{payment_amount}}"}, {"{{payment_currency}}"}, {"{{receipt_reference}}"}, {"{{booking_title}}"}, {"{{booking_date}}"}, {"{{booking_time}}"}. Les variables non pertinentes sont rejetées par le serveur.</p>
        {!canManage && <p className="text-sm muted">Lecture seule · permission manage_notifications requise.</p>}
        <div className="flex flex-wrap justify-end gap-2">
          {selectedId && <Button type="button" variant="outline" disabled={!editable || busy} onClick={() => { if (window.confirm("Supprimer définitivement ce modèle ?")) remove.mutate(selectedId); }}>Supprimer</Button>}
          <Button type="button" variant="outline" disabled={!editable || busy} onClick={() => previewTemplate.mutate()}>{previewTemplate.isPending ? "Prévisualisation…" : "Prévisualiser FR / EN"}</Button>
          {selectedId && <Button type="button" variant="outline" disabled={busy} onClick={() => { setSelectedId(""); setDraft(emptyTemplate()); setPreview(null); }}>Nouveau</Button>}
          <Button type="submit" disabled={!editable || busy}>{save.isPending ? "Enregistrement…" : "Enregistrer"}</Button>
        </div>
        {preview && <div className="grid gap-3 rounded-xl border border-[var(--border)] p-3 sm:grid-cols-2">
          {(["fr", "en"] as const).map(language => <div key={language} className="min-w-0"><h3 className="text-sm font-semibold">{language === "fr" ? "Aperçu français" : "English preview"}</h3>{preview[language].subject && <p className="mt-2 text-sm font-medium">{preview[language].subject}</p>}<p className="mt-1 whitespace-pre-wrap text-sm">{preview[language].body}</p></div>)}
          <p className="text-xs muted sm:col-span-2">Aperçu uniquement · aucun message n’a été envoyé.</p>
        </div>}
      </form>}
    </Panel>
  </div>;
}

function EstablishmentSelect({ records, value, onChange }: { records: NotificationEstablishmentSettings[]; value: string; onChange: (value: string) => void }) {
  return <SelectField label="Établissement" value={value} onChange={onChange}>
    {records.map(record => <option key={record.establishment_id} value={record.establishment_id}>{record.establishment_name} · {record.organization_name}</option>)}
  </SelectField>;
}

function EstablishmentSettingsPanel({ records, loading, error, siteId, onSiteChange }: {
  records: NotificationEstablishmentSettings[];
  loading: boolean;
  error: unknown;
  siteId: string;
  onSiteChange: (value: string) => void;
}) {
  const queryClient = useQueryClient();
  const selected = records.find(record => record.establishment_id === siteId);
  const save = useMutation({
    mutationFn: (body: { establishment_id: string; is_enabled?: boolean; default_language?: "fr" | "en" }) => settingsApi.saveNotificationEstablishmentSettings(body),
    onSuccess: async () => {
      toast.success("Préférences de l’établissement enregistrées.");
      await queryClient.invalidateQueries({ queryKey: ["settings", "notification-establishment-settings"] });
    },
    onError: error => toast.error(errorMessage(error)),
  });
  return <Panel title="Préférences par établissement" description="Le fournisseur reste partagé par organisation. Les règles décident quels événements et canaux cet établissement autorise.">
    {loading ? <LoadingState label="Chargement des établissements…" />
      : error ? <ErrorState title="Préférences indisponibles" detail={errorMessage(error)} />
        : records.length === 0 ? <EmptyState title="Aucun établissement accessible" detail="Vérifiez votre permission view_notifications." />
          : <>
            <EstablishmentSelect records={records} value={siteId} onChange={onSiteChange} />
            {selected && <div className="mt-4 space-y-4">
              <label className="flex items-center justify-between gap-4 text-sm">
                <span><span className="block font-medium">Automatisations actives</span><span className="text-xs muted">Désactivées par défaut jusqu’à activation explicite.</span></span>
                <input type="checkbox" checked={selected.is_enabled} disabled={!selected.can_manage || save.isPending} onChange={event => save.mutate({ establishment_id: siteId, is_enabled: event.target.checked })} className="size-5 accent-orange-600" />
              </label>
              <SelectField label="Langue par défaut" value={selected.default_language} onChange={value => save.mutate({ establishment_id: siteId, default_language: value as "fr" | "en" })} disabled={!selected.can_manage || save.isPending}>
                <option value="fr">Français</option><option value="en">English</option>
              </SelectField>
              {!selected.can_manage && <p className="text-sm muted">Lecture seule · permission manage_notifications requise.</p>}
            </div>}
          </>}
  </Panel>;
}

function AutomationRulesPanel({ records, loading, error, siteId, onSiteChange }: {
  records: NotificationEstablishmentSettings[];
  loading: boolean;
  error: unknown;
  siteId: string;
  onSiteChange: (value: string) => void;
}) {
  const queryClient = useQueryClient();
  const selected = records.find(record => record.establishment_id === siteId);
  const [eventType, setEventType] = useState<NotificationEventType>("SUBSCRIPTION_EXPIRING");
  const [channel, setChannel] = useState<CommunicationChannel>("EMAIL");
  const [templateId, setTemplateId] = useState("");
  const [leadDays, setLeadDays] = useState(7);
  const [leadMinutes, setLeadMinutes] = useState(60);
  const templates = useQuery({
    queryKey: ["settings", "notification-templates", selected?.organization_id],
    queryFn: ({ signal }) => settingsApi.notificationTemplates(selected!.organization_id, signal),
    enabled: Boolean(selected?.organization_id),
  });
  const providers = useQuery({
    queryKey: ["settings", "communication-settings"],
    queryFn: ({ signal }) => settingsApi.communicationSettings(signal),
  });
  const rules = useQuery({
    queryKey: ["settings", "notification-automations", siteId],
    queryFn: ({ signal }) => settingsApi.notificationAutomationRules(siteId, signal),
    enabled: Boolean(siteId),
  });
  const invalidate = async () => queryClient.invalidateQueries({ queryKey: ["settings", "notification-automations", siteId] });
  const create = useMutation({
    mutationFn: () => settingsApi.createNotificationAutomationRule({
      establishment_id: siteId,
      event_type: eventType,
      channel,
      template: templateId,
      enabled: true,
      lead_days: eventType === "SUBSCRIPTION_EXPIRING" ? leadDays : 0,
      lead_minutes: eventType === "BOOKING_REMINDER" ? leadMinutes : 0,
    }),
    onSuccess: async () => { toast.success("Automatisation créée."); setTemplateId(""); await invalidate(); },
    onError: error => toast.error(errorMessage(error)),
  });
  const change = useMutation({
    mutationFn: ({ rule, enabled }: { rule: NotificationAutomationRule; enabled: boolean }) => settingsApi.updateNotificationAutomationRule(rule.id, { enabled }),
    onSuccess: invalidate,
    onError: error => toast.error(errorMessage(error)),
  });
  const remove = useMutation({
    mutationFn: settingsApi.deleteNotificationAutomationRule,
    onSuccess: async () => { toast.success("Automatisation supprimée."); await invalidate(); },
    onError: error => toast.error(errorMessage(error)),
  });
  const validTemplates = (templates.data?.results ?? []).filter(template => template.is_active && template.event_type === eventType && template.channel === channel);
  const channelProvider = providers.data?.results.find(provider => provider.organization_id === selected?.organization_id && provider.channel === channel);
  const recordsForSite = rules.data?.results ?? [];
  const editable = Boolean(selected?.can_manage && selected.is_enabled);
  return <Panel title="Automatisations" description="Chaque règle associe un événement réel, un canal, un modèle actif et, si nécessaire, un délai.">
    {records.length === 0 ? <EmptyState title="Aucun établissement accessible" detail="Aucune règle ne peut être configurée sans accès à un établissement." />
      : <>
        <EstablishmentSelect records={records} value={siteId} onChange={value => { onSiteChange(value); setTemplateId(""); }} />
        {selected && !selected.is_enabled && <p className="mt-3 rounded-xl bg-black/[.03] p-3 text-sm muted dark:bg-white/[.04]">Activez d’abord les automatisations dans l’onglet Établissements.</p>}
        {providers.isError && <p className="mt-3 text-sm text-red-700">{errorMessage(providers.error)}</p>}
        {selected?.is_enabled && providers.data && (!channelProvider?.is_configured || !channelProvider.is_active) && <p className="mt-3 rounded-xl bg-black/[.03] p-3 text-sm muted dark:bg-white/[.04]">Le canal {channel} est absent, inactif ou incomplet pour cette organisation. La règle peut être préparée, mais aucun message ne sera distribué avant configuration.</p>}
        {rules.isLoading ? <div className="mt-4"><LoadingState label="Chargement des règles…" /></div>
          : rules.isError ? <div className="mt-4"><ErrorState title="Règles indisponibles" detail={errorMessage(rules.error)} /></div>
            : recordsForSite.length ? <div className="mt-4 divide-y divide-[var(--border)]">{recordsForSite.map(rule => <div key={rule.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div className="min-w-0"><p className="font-medium">{eventLabels[rule.event_type]} · {rule.channel}</p><p className="text-xs muted">{rule.lead_days ? `${rule.lead_days} jour(s) avant` : rule.lead_minutes ? `${rule.lead_minutes} minute(s) avant` : "Événement immédiat"} · modèle {templates.data?.results.find(template => template.id === rule.template)?.code ?? rule.template}</p></div>
              <div className="flex items-center gap-3"><label className="flex items-center gap-2 text-sm"><span>{rule.enabled ? "Actif" : "Inactif"}</span><input type="checkbox" checked={rule.enabled} disabled={!selected?.can_manage || change.isPending} onChange={event => change.mutate({ rule, enabled: event.target.checked })} className="size-4 accent-orange-600" /></label><Button type="button" variant="outline" disabled={!selected?.can_manage || remove.isPending} onClick={() => { if (window.confirm("Supprimer cette règle d’automatisation ?")) remove.mutate(rule.id); }}>Supprimer</Button></div>
            </div>)}</div>
              : <div className="mt-4"><EmptyState title="Aucune automatisation" detail="Les règles sont inactives par défaut et doivent être créées explicitement." /></div>}
        <form className="mt-5 grid gap-4 border-t border-[var(--border)] pt-4 sm:grid-cols-2" onSubmit={event => { event.preventDefault(); create.mutate(); }}>
          <SelectField label="Événement" value={eventType} onChange={value => { setEventType(value as NotificationEventType); setTemplateId(""); }}>
            {eventTypes.map(type => <option key={type} value={type}>{eventLabels[type]}</option>)}
          </SelectField>
          <SelectField label="Canal" value={channel} onChange={value => { setChannel(value as CommunicationChannel); setTemplateId(""); }}>
            {channels.map(value => <option key={value} value={value}>{value}</option>)}
          </SelectField>
          {eventType === "SUBSCRIPTION_EXPIRING" && <label className="block text-sm font-medium">Délai avant expiration (jours)<input className={inputClass} type="number" min={1} max={365} value={leadDays} onChange={event => setLeadDays(Number(event.target.value))} required /></label>}
          {eventType === "BOOKING_REMINDER" && <label className="block text-sm font-medium">Délai avant la séance (minutes)<input className={inputClass} type="number" min={1} max={10080} value={leadMinutes} onChange={event => setLeadMinutes(Number(event.target.value))} required /></label>}
          <SelectField label="Modèle actif" value={templateId} onChange={setTemplateId}>
            <option value="">Sélectionner un modèle</option>
            {validTemplates.map(template => <option key={template.id} value={template.id}>{template.code}</option>)}
          </SelectField>
          {templates.isError && <p className="text-sm text-red-700 sm:col-span-2">{errorMessage(templates.error)}</p>}
          {!selected?.can_manage && <p className="text-sm muted sm:col-span-2">Lecture seule · permission manage_notifications requise.</p>}
          <div className="flex justify-end sm:col-span-2"><Button type="submit" disabled={!editable || !templateId || create.isPending || templates.isLoading}>{create.isPending ? "Création…" : "Créer l’automatisation"}</Button></div>
        </form>
      </>}
  </Panel>;
}

function DeliveryHistoryPanel({ records, loading, error, siteId, onSiteChange }: {
  records: NotificationEstablishmentSettings[];
  loading: boolean;
  error: unknown;
  siteId: string;
  onSiteChange: (value: string) => void;
}) {
  const queryClient = useQueryClient();
  const selected = records.find(record => record.establishment_id === siteId);
  const [page, setPage] = useState(1);
  const deliveries = useQuery({
    queryKey: ["settings", "notification-deliveries", siteId, page],
    queryFn: ({ signal }) => settingsApi.notificationDeliveries(siteId, page, signal),
    enabled: Boolean(siteId),
  });
  const retry = useMutation({
    mutationFn: settingsApi.retryNotificationDelivery,
    onSuccess: async delivery => {
      if (delivery.quarantined_at) toast.error(`Livraison mise en quarantaine : ${delivery.quarantine_reason || "contexte d’origine insuffisant"}.`);
      else if (delivery.status === "ACCEPTED") toast.success("Le fournisseur a accepté la requête; la livraison finale n’est pas confirmée.");
      else if (delivery.status === "FAILED") toast.error(delivery.last_error || "La notification n’a pas été acceptée.");
      else toast(`État de la notification : ${delivery.status}.`);
      await queryClient.invalidateQueries({ queryKey: ["settings", "notification-deliveries", siteId] });
    },
    onError: error => toast.error(errorMessage(error)),
  });
  return <Panel title="Historique des notifications" description="« Accepté » signifie que le fournisseur a accepté la requête; cela ne confirme pas la livraison finale. Les anciennes livraisons sans établissement ne sont visibles qu’au propriétaire et restent en quarantaine.">
    {loading ? <LoadingState label="Chargement des établissements…" />
      : error ? <ErrorState title="Historique indisponible" detail={errorMessage(error)} />
        : records.length === 0 ? <EmptyState title="Aucun établissement accessible" detail="L’historique est isolé par établissement." />
          : <>
            <EstablishmentSelect records={records} value={siteId} onChange={value => { setPage(1); onSiteChange(value); }} />
            {deliveries.isLoading ? <div className="mt-4"><LoadingState label="Chargement de l’historique…" /></div>
              : deliveries.isError ? <div className="mt-4"><ErrorState title="Historique indisponible" detail={errorMessage(deliveries.error)} /></div>
                : (deliveries.data?.results.length ?? 0) === 0 ? <div className="mt-4"><EmptyState title="Aucune notification" detail="Les automatisations ne génèrent une livraison qu’après un événement métier admissible." /></div>
                  : <>
                    <div className="mt-4 overflow-x-auto"><table className="w-full min-w-[640px] text-left text-sm">
                      <thead><tr className="border-b border-[var(--border)] text-xs muted"><th className="py-2 pr-3">Date</th><th className="py-2 pr-3">Type</th><th className="py-2 pr-3">Canal</th><th className="py-2 pr-3">Statut</th><th className="py-2 pr-3">Tentatives</th><th className="py-2">Action</th></tr></thead>
                      <tbody>{deliveries.data?.results.map(delivery => <DeliveryRow key={delivery.id} delivery={delivery} canManage={Boolean(selected?.can_manage)} pending={retry.isPending} onRetry={() => retry.mutate(delivery.id)} />)}</tbody>
                    </table></div>
                    {deliveries.data?.next && <div className="mt-4 flex justify-end"><Button type="button" variant="outline" onClick={() => setPage(current => current + 1)}>Charger les notifications suivantes</Button></div>}
                  </>}
          </>}
  </Panel>;
}

function DeliveryRow({ delivery, canManage, pending, onRetry }: { delivery: NotificationDeliveryRecord; canManage: boolean; pending: boolean; onRetry: () => void }) {
  const statusLabels: Record<NotificationDeliveryRecord["status"], string> = {
    PENDING: "En attente",
    PROCESSING: "En cours",
    ACCEPTED: "Accepté par le fournisseur",
    DELIVERED: "Livré",
    SENT: "Envoyé (ancien statut)",
    FAILED: "Échec",
    CANCELLED: "Annulé",
  };
  return <tr className="border-b border-[var(--border)] align-top">
    <td className="py-3 pr-3">{new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short" }).format(new Date(delivery.created_at))}</td>
    <td className="py-3 pr-3">{delivery.event_type ? eventLabel(delivery.event_type) : delivery.message_kind}</td>
    <td className="py-3 pr-3">{delivery.channel}</td>
    <td className="py-3 pr-3">
      <span>{delivery.quarantined_at ? "En quarantaine" : statusLabels[delivery.status]}</span>
      {delivery.quarantined_at
        ? <p className="mt-1 max-w-xs text-xs muted">Non envoyée : {delivery.quarantine_reason || "Contexte d’origine insuffisant."}</p>
        : delivery.last_error && <p className="mt-1 max-w-xs text-xs text-red-700">{delivery.last_error}</p>}
    </td>
    <td className="py-3 pr-3">{delivery.attempts}</td>
    <td className="py-2">{delivery.status === "FAILED" && !delivery.quarantined_at && canManage && <Button type="button" variant="outline" disabled={pending} onClick={onRetry}>Relancer</Button>}</td>
  </tr>;
}

export function NotificationAutomationAdmin({
  section,
  organizationId,
  organizations,
}: {
  section: AdminSection;
  organizationId: string;
  organizations: OrganizationOption[];
}) {
  const { user } = useSession();
  const establishments = useQuery({
    queryKey: ["settings", "notification-establishment-settings"],
    queryFn: ({ signal }) => settingsApi.notificationEstablishmentSettings(signal),
    enabled: section !== "templates",
  });
  const records = establishments.data?.results ?? [];
  const { siteId, setSiteId } = useSelectedEstablishment(records, user?.active_establishment_id ?? null);
  const [selectedOrganizationId, setSelectedOrganizationId] = useState("");
  const activeOrganizationId = organizations.some(item => item.id === selectedOrganizationId)
    ? selectedOrganizationId
    : organizations.some(item => item.id === organizationId)
      ? organizationId
      : organizations[0]?.id ?? "";
  const selectedOrganization = organizations.find(item => item.id === activeOrganizationId);

  if (section === "templates") return <div className="space-y-4">
    {organizations.length > 1 && <Panel title="Organisation"><SelectField label="Modèles de l’organisation" value={activeOrganizationId} onChange={setSelectedOrganizationId}>{organizations.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</SelectField></Panel>}
    <TemplateEditor key={activeOrganizationId} organizationId={activeOrganizationId} canManage={Boolean(selectedOrganization?.can_manage)} />
  </div>;

  if (section === "establishments") return <EstablishmentSettingsPanel
    records={records}
    loading={establishments.isLoading}
    error={establishments.error}
    siteId={siteId}
    onSiteChange={setSiteId}
  />;
  if (section === "automations") return <AutomationRulesPanel
    records={records}
    loading={establishments.isLoading}
    error={establishments.error}
    siteId={siteId}
    onSiteChange={setSiteId}
  />;
  return <DeliveryHistoryPanel
    records={records}
    loading={establishments.isLoading}
    error={establishments.error}
    siteId={siteId}
    onSiteChange={setSiteId}
  />;
}

function useSelectedEstablishment(records: NotificationEstablishmentSettings[], activeId: string | null) {
  const [selectedId, setSelectedId] = useState("");
  const siteId = records.some(record => record.establishment_id === selectedId)
    ? selectedId
    : records.some(record => record.establishment_id === activeId)
      ? activeId ?? ""
      : records[0]?.establishment_id ?? "";
  return { siteId, setSiteId: setSelectedId };
}
