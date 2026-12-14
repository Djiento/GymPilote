"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ApiError } from "@/lib/api";
import { portalApi, type ClientNotificationPreferences, type PortalBooking, type PortalDashboard, type PortalDiaryEntry, type PortalPayment, type PortalProfile, type PortalSubscription } from "@/lib/portal-api";
import { operationsApi } from "@/lib/operations-api";
import { useSession } from "@/hooks/use-session";
import { Pagination } from "@/components/ui/pagination";
import { EmptyState, ErrorState, LoadingState } from "@/components/ui/states";
import { Button } from "@/components/ui/button";

export type PortalSection = "dashboard" | "subscription" | "payments" | "attendance" | "training" | "nutrition" | "bookings" | "notifications" | "profile";

const sectionMeta: Record<PortalSection, { title: string; description: string }> = {
  dashboard: { title: "Mon espace", description: "Votre activité et les informations utiles de votre salle." },
  subscription: { title: "Mon abonnement", description: "Formule, période et historique transmis par votre salle." },
  payments: { title: "Mes paiements", description: "Historique personnel, statuts et remboursements confirmés." },
  attendance: { title: "Mes présences", description: "Historique de vos passages dans les établissements rattachés." },
  training: { title: "Mes entraînements", description: "Programmes attribués et séances réalisées." },
  nutrition: { title: "Mon suivi nutritionnel", description: "Programme prescrit et journal alimentaire personnel." },
  bookings: { title: "Mes réservations", description: "Créneaux à venir et inscription validée par le serveur." },
  notifications: { title: "Mes notifications", description: "Messages adressés à votre compte GymPilote." },
  profile: { title: "Mon profil", description: "Informations personnelles modifiables autorisées par GymPilote." },
};

function message(error: unknown) { return error instanceof ApiError ? error.message : error instanceof Error ? error.message : "Une erreur inattendue est survenue."; }
function rows<T>(data: { results?: T[] } | T[] | undefined): T[] { return Array.isArray(data) ? data : data?.results ?? []; }
function count(data: { count?: number } | unknown[] | undefined) { return Array.isArray(data) ? data.length : data?.count ?? 0; }
function hasNext(data: { next?: string | null } | unknown[] | undefined) { return !Array.isArray(data) && Boolean(data?.next); }
function money(amount: string, currency: string) { return `${new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 }).format(Number(amount))} ${currency}`; }
function date(value: string | null | undefined, withTime = false) { if (!value) return "—"; const parsed = new Date(value); return Number.isNaN(parsed.getTime()) ? value : new Intl.DateTimeFormat("fr-FR", withTime ? { dateStyle: "medium", timeStyle: "short" } : { dateStyle: "medium" }).format(parsed); }
function statusLabel(value: string) { return ({ ACTIVE: "Actif", PAUSED: "Suspendu", SUSPENDED: "Suspendu", PENDING_PAYMENT: "En attente", SCHEDULED: "Programmé", EXPIRED: "Expiré", CANCELLED: "Annulé", CONFIRMED: "Confirmé", PARTIALLY_REFUNDED: "Partiellement remboursé", REFUNDED: "Remboursé", PENDING: "En attente", FAILED: "Échoué", COMPLETED: "Terminé", BOOKED: "Réservé", WAITLISTED: "Liste d’attente", ATTENDED: "Présent", NO_SHOW: "Absent", PLANNED: "Prévu", PARTIALLY_COMPLETED: "Partiellement réalisé", SKIPPED: "Non renseigné par le coach", NOT_REPORTED: "Non renseigné" } as Record<string, string>)[value] ?? value; }

function Panel({ title, children, action }: { title: string; children: React.ReactNode; action?: React.ReactNode }) { return <section className="panel min-w-0 p-4 sm:p-5"><div className="mb-4 flex flex-wrap items-center justify-between gap-2"><h2 className="font-semibold">{title}</h2>{action}</div>{children}</section>; }
function DataList<T>({ title, data, loading, error, page, setPage, render, empty }: { title: string; data: { results?: T[]; count?: number; next?: string | null } | T[] | undefined; loading: boolean; error: unknown; page: number; setPage: (page: number) => void; render: (item: T) => React.ReactNode; empty: string }) {
  if (loading) return <LoadingState label={`Chargement : ${title.toLowerCase()}…`} />;
  if (error) return <ErrorState title={`${title} indisponible`} detail={message(error)} />;
  const items = rows(data);
  const total = count(data);
  return <Panel title={title}>{items.length ? <div className="divide-y divide-[var(--border)]">{items.map((item, index) => <div key={String((item as { id?: string }).id ?? index)} className="py-3 first:pt-0 last:pb-0">{render(item)}</div>)}</div> : <EmptyState title={empty} detail="Aucune donnée personnelle n’a été retournée par le serveur." />}{total > 25 && <div className="mt-4"><Pagination page={page} pageCount={Math.ceil(total / 25)} onPageChange={setPage} /></div>}{total <= 25 && hasNext(data) && <div className="mt-4"><Button variant="outline" onClick={() => setPage(page + 1)}>Charger la page suivante</Button></div>}</Panel>;
}

function SubscriptionCard({ item }: { item: PortalSubscription }) {
  return <article className="rounded-xl border border-[var(--border)] p-3"><div className="flex flex-wrap justify-between gap-2"><h3 className="font-medium">{item.plan_name_snapshot} · {item.number}</h3><span className="badge">{statusLabel(item.status)}</span></div><p className="mt-2 text-sm muted">{item.establishment_name} · {date(item.start_date)} — {date(item.end_date)}</p><p className="mt-1 text-sm">Montant enregistré : {money(item.amount_due, item.currency)}</p>{item.status === "ACTIVE" && <p className="mt-1 text-sm">{item.days_remaining} jour{item.days_remaining > 1 ? "s" : ""} restant{item.days_remaining > 1 ? "s" : ""} (calcul du serveur selon le fuseau de GymPilote).</p>}{item.current_pause && <p className="mt-2 text-sm">Pause en cours · reprise prévue : {date(item.current_pause.planned_resume_date)} · {item.current_pause.reason}</p>}</article>;
}

function PaymentCard({ item }: { item: PortalPayment }) { return <article className="rounded-xl border border-[var(--border)] p-3"><div className="flex flex-wrap justify-between gap-2"><h3 className="font-medium">{item.reference}</h3><span className="badge">{statusLabel(item.status)}</span></div><p className="mt-2 text-sm">{money(item.amount, item.currency)} · {item.payment_method_name}</p><p className="text-sm muted">{date(item.created_at, true)}{item.description ? ` · ${item.description}` : ""}</p>{item.refunds.length > 0 && <div className="mt-3 border-t border-[var(--border)] pt-2"><p className="text-xs font-semibold">Remboursements associés</p>{item.refunds.map(refund => <p key={refund.id} className="mt-1 text-sm">{refund.reference} · {money(refund.amount, refund.currency)} · {statusLabel(refund.status)} · {date(refund.created_at, true)}</p>)}</div>}</article>; }

function ProfileForm({ profile, userId }: { profile: PortalProfile; userId: string }) {
  const client = useQueryClient();
  const [form, setForm] = useState({ first_name: profile.first_name, last_name: profile.last_name, birth_date: profile.birth_date ?? "", sex: profile.sex ?? "", phone: profile.phone, secondary_phone: profile.secondary_phone, email: profile.email, address: profile.address, city: profile.city, country: profile.country });
  const update = useMutation({ mutationFn: () => portalApi.updateProfile({ ...form, birth_date: form.birth_date || null, sex: form.sex || "" }), onSuccess: async () => { await client.invalidateQueries({ queryKey: ["portal", userId] }); toast.success("Profil mis à jour."); }, onError: error => toast.error(message(error)) });
  const change = (key: keyof typeof form, value: string) => setForm(current => ({ ...current, [key]: value }));
  const field = (label: string, key: keyof typeof form, type = "text", maxLength = 150) => <label className="block text-sm"><span className="mb-1 block font-medium">{label}</span><input type={type} maxLength={maxLength} value={form[key]} onChange={event => change(key, event.target.value)} className="h-11 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3" /></label>;
  return <Panel title="Coordonnées personnelles"><form className="grid gap-4 sm:grid-cols-2" onSubmit={event => { event.preventDefault(); update.mutate(); }}>
    {field("Prénom", "first_name")}{field("Nom", "last_name")}{field("Téléphone", "phone", "tel", 30)}{field("Téléphone secondaire", "secondary_phone", "tel", 30)}{field("E-mail de contact", "email", "email", 254)}{field("Date de naissance", "birth_date", "date")}<label className="block text-sm"><span className="mb-1 block font-medium">Sexe</span><select value={form.sex} onChange={event => change("sex", event.target.value)} className="h-11 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3"><option value="">Non précisé</option><option value="FEMALE">Femme</option><option value="MALE">Homme</option><option value="OTHER">Autre</option></select></label>{field("Ville", "city", "text", 100)}{field("Pays", "country", "text", 100)}<label className="block text-sm sm:col-span-2"><span className="mb-1 block font-medium">Adresse</span><textarea maxLength={3000} value={form.address} onChange={event => change("address", event.target.value)} className="min-h-24 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] p-3" /></label><div className="sm:col-span-2"><Button disabled={update.isPending}>{update.isPending ? "Enregistrement…" : "Enregistrer mes informations"}</Button><p className="mt-2 text-xs muted">Votre adresse de connexion, votre compte, votre rôle et votre établissement ne sont pas modifiables ici.</p></div>
  </form></Panel>;
}

function ClientNotificationPreferencesPanel({ userId }: { userId: string }) {
  const queryClient = useQueryClient();
  const preferences = useQuery({
    queryKey: ["portal", userId, "notification-preferences"],
    queryFn: ({ signal }) => portalApi.notificationPreferences(signal),
  });
  if (preferences.isLoading) return <LoadingState label="Chargement des préférences de communication…" />;
  if (preferences.isError || !preferences.data) return <ErrorState title="Préférences indisponibles" detail={message(preferences.error)} />;
  return <ClientNotificationPreferencesForm
    key={userId}
    initial={preferences.data}
    onSaved={() => queryClient.invalidateQueries({ queryKey: ["portal", userId, "notification-preferences"] })}
  />;
}

function ClientNotificationPreferencesForm({
  initial,
  onSaved,
}: {
  initial: ClientNotificationPreferences;
  onSaved: () => void;
}) {
  const [form, setForm] = useState(initial);
  const save = useMutation({
    mutationFn: () => portalApi.updateNotificationPreferences({
      preferred_language: form.preferred_language,
      email_enabled: form.email_enabled,
      sms_enabled: form.sms_enabled,
      whatsapp_enabled: form.whatsapp_enabled,
      transactional_enabled: form.transactional_enabled,
      reminders_enabled: form.reminders_enabled,
      promotional_enabled: form.promotional_enabled,
    }),
    onSuccess: () => {
      onSaved();
      toast.success("Préférences de communication enregistrées.");
    },
    onError: error => toast.error(message(error)),
  });
  const toggle = (field: "email_enabled" | "sms_enabled" | "whatsapp_enabled" | "transactional_enabled" | "reminders_enabled" | "promotional_enabled") => (
    <label key={field} className="flex items-center justify-between gap-4 py-3 text-sm">
      <span>{({
        email_enabled: "E-mail",
        sms_enabled: "SMS",
        whatsapp_enabled: "WhatsApp",
        transactional_enabled: "Messages transactionnels",
        reminders_enabled: "Rappels",
        promotional_enabled: "Messages promotionnels (consentement)",
      } as Record<typeof field, string>)[field]}</span>
      <input
        type="checkbox"
        checked={Boolean(form[field])}
        disabled={save.isPending}
        onChange={event => setForm(current => ({ ...current, [field]: event.target.checked }))}
        className="size-5 accent-orange-600"
      />
    </label>
  );
  return <Panel title="Préférences de communication">
    <form onSubmit={event => { event.preventDefault(); save.mutate(); }}>
      <label className="block text-sm font-medium">Langue préférée
        <select
          value={form.preferred_language}
          onChange={event => setForm(current => ({ ...current, preferred_language: event.target.value as typeof current.preferred_language }))}
          className="mt-1 h-11 w-full rounded-xl border border-[var(--border)] bg-[var(--surface)] px-3"
          disabled={save.isPending}
        >
          <option value="">Langue de l’établissement</option>
          <option value="fr">Français</option>
          <option value="en">English</option>
        </select>
      </label>
      <div className="mt-3 divide-y divide-[var(--border)]">
        {toggle("email_enabled")}
        {toggle("sms_enabled")}
        {toggle("whatsapp_enabled")}
        {toggle("transactional_enabled")}
        {toggle("reminders_enabled")}
        {toggle("promotional_enabled")}
      </div>
      <p className="mt-2 text-xs muted">Les messages promotionnels restent désactivés tant que vous ne donnez pas votre consentement. Les préférences transactionnelles et de rappel sont séparées.</p>
      <div className="mt-4 flex justify-end"><Button type="submit" disabled={save.isPending}>{save.isPending ? "Enregistrement…" : "Enregistrer mes préférences"}</Button></div>
    </form>
  </Panel>;
}

export function PortalPage({ section }: { section: PortalSection }) {
  const { user } = useSession();
  const userId = user?.id ?? "anonymous";
  const [page, setPage] = useState(1);
  const [notificationPage, setNotificationPage] = useState(1);
  const dashboard = useQuery({ queryKey: ["portal", userId, "dashboard"], queryFn: ({ signal }) => portalApi.dashboard(signal), enabled: section === "dashboard" });
  const profile = useQuery({ queryKey: ["portal", userId, "profile"], queryFn: ({ signal }) => portalApi.profile(signal), enabled: section === "profile" });
  const subscriptions = useQuery({ queryKey: ["portal", userId, "subscriptions", page], queryFn: ({ signal }) => portalApi.subscriptions(page, signal), enabled: section === "subscription" });
  const payments = useQuery({ queryKey: ["portal", userId, "payments", page], queryFn: ({ signal }) => portalApi.payments(page, signal), enabled: section === "payments" });
  const attendance = useQuery({ queryKey: ["portal", userId, "attendance", page], queryFn: ({ signal }) => portalApi.attendance(page, signal), enabled: section === "attendance" });
  const training = useQuery({ queryKey: ["portal", userId, "training", page], queryFn: ({ signal }) => portalApi.training(page, signal), enabled: section === "training" });
  const workouts = useQuery({ queryKey: ["portal", userId, "workouts", page], queryFn: ({ signal }) => portalApi.workouts(page, signal), enabled: section === "training" });
  const nutrition = useQuery({ queryKey: ["portal", userId, "nutrition", page], queryFn: ({ signal }) => portalApi.nutrition(page, signal), enabled: section === "nutrition" });
  const diary = useQuery({ queryKey: ["portal", userId, "diary", page], queryFn: ({ signal }) => portalApi.diary(page, signal), enabled: section === "nutrition" });
  const bookings = useQuery({ queryKey: ["portal", userId, "bookings", page], queryFn: ({ signal }) => portalApi.bookings(page, signal), enabled: section === "bookings" });
  const notifications = useQuery({ queryKey: ["portal", userId, "notifications", notificationPage], queryFn: ({ signal }) => operationsApi.notifications({ page: notificationPage }, signal), enabled: section === "notifications" });
  const queryClient = useQueryClient();
  const book = useMutation({ mutationFn: ({ id, cancel }: { id: string; cancel: boolean }) => cancel ? portalApi.cancelBooking(id) : portalApi.book(id), onSuccess: async result => { await queryClient.invalidateQueries({ queryKey: ["portal", userId, "bookings"] }); toast.success(result.status === "WAITLISTED" ? "Vous êtes inscrit sur la liste d’attente." : result.status === "CANCELLED" ? "Inscription annulée." : "Inscription confirmée par la salle."); }, onError: error => toast.error(message(error)) });
  const readNotification = useMutation({ mutationFn: operationsApi.markRead, onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: ["portal", userId, "notifications"] }); }, onError: error => toast.error(message(error)) });

  if (section === "dashboard") {
    if (dashboard.isLoading) return <LoadingState label="Chargement de votre espace…" />;
    if (dashboard.isError || !dashboard.data) return <ErrorState title="Votre espace est indisponible" detail={message(dashboard.error)} />;
    return <div><PageTitle section={section} /><Dashboard data={dashboard.data} /></div>;
  }
  if (section === "profile") {
    if (profile.isLoading) return <LoadingState label="Chargement de votre profil…" />;
    if (profile.isError || !profile.data) return <ErrorState title="Profil indisponible" detail={message(profile.error)} />;
    return <div className="space-y-4"><PageTitle section={section} /><ProfileForm key={profile.data.id} profile={profile.data} userId={userId} /><ClientNotificationPreferencesPanel userId={userId} /></div>;
  }
  return <div className="space-y-4"><PageTitle section={section} />
    {section === "subscription" && <DataList<PortalSubscription> title="Historique des abonnements" data={subscriptions.data} loading={subscriptions.isLoading} error={subscriptions.error} page={page} setPage={setPage} empty="Aucun abonnement dans votre dossier" render={item => <SubscriptionCard item={item} />} />}
    {section === "payments" && <DataList<PortalPayment> title="Historique des paiements" data={payments.data} loading={payments.isLoading} error={payments.error} page={page} setPage={setPage} empty="Aucun paiement dans votre dossier" render={item => <PaymentCard item={item} />} />}
    {section === "attendance" && <DataList title="Historique des présences" data={attendance.data} loading={attendance.isLoading} error={attendance.error} page={page} setPage={setPage} empty="Aucune présence enregistrée" render={(item: { id: string; checked_in_at: string; checked_out_at: string | null; status: string; establishment_name: string }) => <div className="flex flex-wrap justify-between gap-2 text-sm"><span>{item.establishment_name} · {date(item.checked_in_at, true)}{item.checked_out_at ? ` — sortie ${date(item.checked_out_at, true)}` : ""}</span><span className="badge">{statusLabel(item.status)}</span></div>} />}
    {section === "training" && <><DataList title="Programmes attribués" data={training.data} loading={training.isLoading} error={training.error} page={page} setPage={setPage} empty="Aucun programme attribué" render={(item: {id:string;start_date:string;planned_end_date:string|null;status:string;coach_name:string;establishment_name:string;individual_goal:string;program:Record<string,unknown>}) => <article className="rounded-xl border border-[var(--border)] p-3"><div className="flex flex-wrap justify-between gap-2"><strong>{String(item.program.name ?? "Programme sportif")}</strong><span className="badge">{statusLabel(item.status)}</span></div><p className="mt-1 text-sm muted">{item.coach_name} · {item.establishment_name} · {date(item.start_date)} — {date(item.planned_end_date)}</p>{item.individual_goal && <p className="mt-2 text-sm">Objectif : {item.individual_goal}</p>}<p className="mt-2 text-sm">{String(item.program.description ?? "")}</p><ProgramTree value={item.program.program_days} /></article>} /><DataList title="Entraînements réalisés" data={workouts.data} loading={workouts.isLoading} error={workouts.error} page={page} setPage={setPage} empty="Aucun entraînement enregistré" render={(item: {id:string;performed_at:string;status:string;perceived_difficulty:number|null;member_comment:string;coach_comment:string}) => <div><div className="flex flex-wrap justify-between gap-2"><strong>{date(item.performed_at,true)}</strong><span className="badge">{statusLabel(item.status)}</span></div>{item.perceived_difficulty !== null && <p className="mt-1 text-sm">Difficulté ressentie : {item.perceived_difficulty}/10</p>}{item.member_comment && <p className="mt-1 text-sm">Votre note : {item.member_comment}</p>}{item.coach_comment && <p className="mt-1 text-sm muted">Retour du coach : {item.coach_comment}</p>}</div>} /></>}
    {section === "nutrition" && <><DataList title="Programme nutritionnel attribué" data={nutrition.data} loading={nutrition.isLoading} error={nutrition.error} page={page} setPage={setPage} empty="Aucun programme nutritionnel attribué" render={(item: {id:string;starts_on:string;ends_on:string|null;status:string;coach_name:string;establishment_name:string;individual_goal:string;program:Record<string,unknown>}) => <article className="rounded-xl border border-[var(--border)] p-3"><div className="flex flex-wrap justify-between gap-2"><strong>{String(item.program.name ?? "Programme nutritionnel")}</strong><span className="badge">{statusLabel(item.status)}</span></div><p className="mt-1 text-sm muted">{item.coach_name} · {item.establishment_name} · {date(item.starts_on)} — {date(item.ends_on)}</p>{item.individual_goal && <p className="mt-2 text-sm">Objectif : {item.individual_goal}</p>}<p className="mt-2 whitespace-pre-wrap text-sm">{String(item.program.general_recommendations ?? item.program.description ?? "")}</p><ProgramTree value={item.program.nutrition_weeks} /></article>} /><DataList<PortalDiaryEntry> title="Journal alimentaire" data={diary.data} loading={diary.isLoading} error={diary.error} page={page} setPage={setPage} empty="Aucun repas renseigné" render={item => <article><div className="flex flex-wrap justify-between gap-2"><strong>{item.meal_name || "Repas"} · {date(item.meal_date)}</strong><span className="badge">{statusLabel(item.status)}</span></div>{item.consumed_at && <p className="mt-1 text-sm muted">Déclaré le {date(item.consumed_at,true)}</p>}{item.items.length > 0 && <ul className="mt-2 list-inside list-disc text-sm">{item.items.map(food => <li key={food.id}>{food.name}{food.actual_quantity ? ` · ${food.actual_quantity} ${food.unit}` : ""}</li>)}</ul>}{item.member_comment && <p className="mt-2 text-sm">Votre commentaire : {item.member_comment}</p>}{item.coach_observation && <p className="mt-1 text-sm muted">Observation du coach : {item.coach_observation}</p>}</article>} /></>}
    {section === "bookings" && <DataList<PortalBooking> title="Créneaux à venir" data={bookings.data} loading={bookings.isLoading} error={bookings.error} page={page} setPage={setPage} empty="Aucun créneau réservable retourné" render={item => <article className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"><div><h3 className="font-medium">{item.title}</h3><p className="text-sm muted">{item.establishment_name} · {item.coach_name} · {date(item.starts_at,true)} — {date(item.ends_at,true)}</p><p className="text-sm">{item.booked_count}/{item.capacity} places occupées · {item.room || "Salle non précisée"}</p>{item.registration && <p className="mt-1 text-sm font-medium">Votre statut : {statusLabel(item.registration.status)}{item.registration.waitlist_position ? ` · position ${item.registration.waitlist_position}` : ""}</p>}</div>{item.registration && ["BOOKED","WAITLISTED"].includes(item.registration.status) ? <Button variant="outline" disabled={book.isPending} onClick={() => { if (window.confirm("Annuler votre inscription à cette séance ?")) book.mutate({id:item.id,cancel:true}); }}>Annuler</Button> : <Button disabled={book.isPending || !["SCHEDULED"].includes(item.status)} onClick={() => book.mutate({id:item.id,cancel:false})}>Réserver</Button>}</article>} />}
    {section === "notifications" && <DataList title="Notifications personnelles" data={notifications.data} loading={notifications.isLoading} error={notifications.error} page={notificationPage} setPage={setNotificationPage} empty="Aucune notification" render={(item: Record<string, unknown>) => <article><div className="flex flex-wrap justify-between gap-2"><strong>{String(item.title ?? "Notification")}</strong><span className="badge">{item.is_read ? "Lue" : "Non lue"}</span></div><p className="mt-1 whitespace-pre-wrap text-sm">{String(item.message ?? "")}</p><p className="mt-1 text-xs muted">{String(item.category ?? "")} · {date(String(item.created_at ?? ""), true)}</p>{!item.is_read && <Button className="mt-2" variant="outline" disabled={readNotification.isPending} onClick={() => readNotification.mutate(String(item.id))}>Marquer comme lue</Button>}</article>} />}
  </div>;
}

function Dashboard({ data }: { data: PortalDashboard }) {
  const remaining = data.active_subscription?.days_remaining ?? null;
  return <div className="space-y-4"><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4"><div className="panel p-4"><p className="text-xs muted">Adhérent</p><p className="mt-1 font-semibold">{data.profile.first_name} {data.profile.last_name}</p><p className="text-sm muted">{data.profile.code}</p></div><div className="panel p-4"><p className="text-xs muted">Abonnement courant</p>{data.active_subscription ? <><p className="mt-1 font-semibold">{data.active_subscription.plan_name_snapshot}</p><p className="text-sm">{statusLabel(data.active_subscription.status)} · {remaining} jour{remaining !== 1 ? "s" : ""} restant{remaining !== 1 ? "s" : ""}</p></> : <p className="mt-1 text-sm">Aucun abonnement actif ou suspendu.</p>}</div><div className="panel p-4"><p className="text-xs muted">Notifications non lues</p><p className="mt-1 text-2xl font-semibold">{data.unread_notifications}</p></div><div className="panel p-4"><p className="text-xs muted">Établissements</p><p className="mt-1 font-semibold">{data.profile.establishments.map(site => site.display_name || site.name).join(", ") || "Aucun rattachement actif"}</p></div></div><div className="grid gap-4 xl:grid-cols-2"><Panel title="Prochaines séances">{data.upcoming_sessions.length ? <ul className="divide-y divide-[var(--border)]">{data.upcoming_sessions.map(item => <li key={item.id} className="py-3 text-sm"><strong>{item.title}</strong><p className="muted">{item.establishment_name} · {item.coach_name}</p><p className="mt-1">{date(item.starts_at, true)} — {date(item.ends_at, true)}</p><p className="mt-1"><span className="badge">{statusLabel(item.registration_status)}</span>{item.waitlist_position ? ` · position ${item.waitlist_position}` : ""}{item.room ? ` · ${item.room}` : ""}</p></li>)}</ul> : <EmptyState title="Aucune séance à venir" detail="Vous n’avez aucune inscription confirmée ou en liste d’attente." />}</Panel><Panel title="Mon entraînement"><div className="grid gap-3 sm:grid-cols-2"><div><p className="text-xs muted">Programmes actifs ou en pause</p><p className="mt-1 text-2xl font-semibold">{data.training_summary.active_assignments_count}</p></div><div><p className="text-xs muted">Entraînements enregistrés</p><p className="mt-1 text-2xl font-semibold">{data.training_summary.workout_count}</p></div></div>{data.training_summary.latest_workout ? <div className="mt-4 border-t border-[var(--border)] pt-3 text-sm"><strong>{data.training_summary.latest_workout.session_title || "Entraînement"}</strong><p className="muted">{date(data.training_summary.latest_workout.performed_at, true)} · {statusLabel(data.training_summary.latest_workout.status)}</p>{data.training_summary.latest_workout.perceived_difficulty !== null && <p>Difficulté ressentie : {data.training_summary.latest_workout.perceived_difficulty}/10</p>}</div> : <p className="mt-4 text-sm muted">Aucun entraînement enregistré.</p>}</Panel></div><div className="grid gap-4 xl:grid-cols-2"><Panel title="Derniers paiements">{data.recent_payments.length ? <div className="space-y-2">{data.recent_payments.map(item => <PaymentCard key={item.id} item={item} />)}</div> : <EmptyState title="Aucun paiement" detail="Aucun paiement personnel n’est disponible." />}</Panel><Panel title="Dernières présences">{data.recent_attendance.length ? <ul className="divide-y divide-[var(--border)]">{data.recent_attendance.map(item => <li key={item.id} className="py-3 text-sm"><strong>{item.establishment_name}</strong><p className="muted">{date(item.checked_in_at,true)} · {statusLabel(item.status)}</p></li>)}</ul> : <EmptyState title="Aucune présence" detail="Aucun passage n’a encore été enregistré." />}</Panel></div></div>;
}

function PageTitle({ section }: { section: PortalSection }) { const meta = sectionMeta[section]; return <header className="mb-4"><h1 className="text-2xl font-semibold tracking-tight">{meta.title}</h1><p className="mt-1 text-sm muted">{meta.description}</p></header>; }

function ProgramTree({ value }: { value: unknown }) { if (!Array.isArray(value) || value.length === 0) return <p className="mt-2 text-sm muted">Le détail des séances n’est pas renseigné.</p>; return <details className="mt-3"><summary className="cursor-pointer text-sm font-medium">Afficher le contenu du programme</summary><pre className="mt-2 max-h-80 overflow-auto rounded-lg bg-black/5 p-3 text-xs dark:bg-white/5">{JSON.stringify(value, null, 2)}</pre></details>; }
