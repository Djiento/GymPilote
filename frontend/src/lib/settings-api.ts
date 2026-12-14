import { request } from "@/lib/api";
import type { Paginated } from "@/types/auth";

export type OrganizationRecord = { id: string; name: string; slug: string; is_active: boolean; settings: OrganizationSettings; establishment_count: number };
export type OrganizationSettings = { legal_name: string; registration_number: string; tax_number: string; email: string; phone: string; website: string; address: string; city: string; country: string };
export type EstablishmentRecord = { id: string; organization: string; name: string; code: string; is_active: boolean; settings: EstablishmentSettings };
export type EstablishmentSettings = { display_name: string; logo: string | null; logo_url: string | null; primary_color: string; secondary_color: string; email: string; phone: string; address: string; city: string; country: string; currency: string; timezone: string; receipt_footer: string; allow_online_booking: boolean; is_active: boolean };
export type NotificationPreference = { id: string; user: string; channel: string; enabled: boolean };
export type NotificationProvider = { id: string; organization: string; name: string; channel: "SMS" | "WHATSAPP" | "EMAIL"; adapter: string; is_active: boolean; created_at: string };
export type CommunicationChannel = "EMAIL" | "SMS" | "WHATSAPP";
export type CommunicationSettings = {
  organization_id: string;
  organization_name: string;
  channel: CommunicationChannel;
  provider_id: string | null;
  provider_name: string;
  adapter: string;
  configuration: Record<string, string | number>;
  is_active: boolean;
  is_configured: boolean;
  can_manage: boolean;
  secret_configured: boolean;
  status: "NOT_CONFIGURED" | "CONFIGURED" | "TEST_SUCCEEDED" | "ERROR" | "DISABLED";
  last_test_at: string | null;
  last_test_status: "ACCEPTED" | "FAILED" | "";
  last_test_message: string;
  last_test_reference: string;
};
export type CommunicationTestInput = {
  organization_id: string;
  channel: CommunicationChannel;
  destination: string;
  message?: string;
  subject?: string;
  template_name?: string;
  language?: string;
  components?: Array<Record<string, unknown>>;
};
export type NotificationAdminSection = "providers" | "templates" | "automations" | "establishments" | "history";
export type NotificationEstablishmentSettings = {
  establishment_id: string;
  establishment_name: string;
  organization_id: string;
  organization_name: string;
  is_enabled: boolean;
  default_language: "fr" | "en";
  can_manage: boolean;
};
export type NotificationEventType =
  | "SUBSCRIPTION_EXPIRING"
  | "SUBSCRIPTION_EXPIRED"
  | "SUBSCRIPTION_RENEWED"
  | "PAYMENT_CONFIRMED"
  | "PAYMENT_FAILED"
  | "BOOKING_CONFIRMED"
  | "BOOKING_CANCELLED"
  | "BOOKING_MODIFIED"
  | "BOOKING_REMINDER";
export type MessageTemplateRecord = {
  id: string;
  organization: string;
  channel: CommunicationChannel;
  code: string;
  event_type: NotificationEventType | "";
  subject: string;
  body: string;
  subject_fr: string;
  body_fr: string;
  subject_en: string;
  body_en: string;
  whatsapp_template_fr: string;
  whatsapp_template_en: string;
  is_active: boolean;
};
export type NotificationAutomationRule = {
  id: number;
  establishment: string;
  event_type: NotificationEventType;
  channel: CommunicationChannel;
  template: string;
  enabled: boolean;
  lead_days: number;
  lead_minutes: number;
};
export type NotificationDeliveryRecord = {
  id: string;
  establishment: string | null;
  client: string | null;
  channel: CommunicationChannel;
  event_type: NotificationEventType | "";
  message_kind: "TRANSACTIONAL" | "REMINDER" | "PROMOTIONAL";
  destination: string;
  status: "PENDING" | "PROCESSING" | "ACCEPTED" | "DELIVERED" | "SENT" | "FAILED" | "CANCELLED";
  attempts: number;
  last_error: string;
  quarantined_at: string | null;
  quarantine_reason: string;
  accepted_at: string | null;
  created_at: string;
};
export type MessageTemplateInput = Omit<MessageTemplateRecord, "id" | "organization"> & { organization_id: string };
export type MessageTemplatePreview = {
  fr: { subject: string; body: string };
  en: { subject: string; body: string };
  is_delivery: false;
};
export type AccountRecord = { id: string; email: string; first_name: string; last_name: string; phone: string; is_active: boolean; created_at: string; last_login: string | null };
export type RoleOption = { code: string; label: string };
export type EstablishmentMembershipRecord = { id: string; email: string; first_name: string; last_name: string; role: string; is_active: boolean; joined_at: string };
export type StaffInvitationRecord = { id: string; email: string; first_name: string; last_name: string; role: string; created_at: string; expires_at: string; accepted_at: string | null; revoked_at: string | null };
export type StaffInvitationRecordWithStatus = StaffInvitationRecord & { status: "PENDING" | "ACCEPTED" | "REVOKED" | "EXPIRED" };
export type UserActionEventRecord = { id: string; action: string; actor_email: string | null; target_email: string | null; establishment_name: string | null; context: Record<string, unknown>; created_at: string };

function query(values: Record<string, string | number | null | undefined>) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  const text = params.toString();
  return text ? `?${text}` : "";
}

export const settingsApi = {
  organizations: (page = 1, signal?: AbortSignal) => request<Paginated<OrganizationRecord>>(`/api/organizations/${query({ page })}`, { signal }),
  organization: (id: string, signal?: AbortSignal) => request<OrganizationRecord>(`/api/organizations/${id}/`, { signal }),
  updateOrganization: (id: string, body: Record<string, unknown>) => request<OrganizationRecord>(`/api/organizations/${id}/`, { method: "PATCH", body: JSON.stringify(body) }),
  organizationSettings: (id: string, signal?: AbortSignal) => request<OrganizationSettings>(`/api/organizations/${id}/settings/`, { signal }),
  updateOrganizationSettings: (id: string, body: Record<string, unknown>) => request<OrganizationSettings>(`/api/organizations/${id}/settings/`, { method: "PATCH", body: JSON.stringify(body) }),
  establishments: (params: Record<string, string | number | null | undefined>, signal?: AbortSignal) => request<Paginated<EstablishmentRecord>>(`/api/establishments/${query(params)}`, { signal }),
  establishment: (id: string, signal?: AbortSignal) => request<EstablishmentRecord>(`/api/establishments/${id}/`, { signal }),
  createEstablishment: (organizationId: string, body: { name: string; code: string }) => request<EstablishmentRecord>(`/api/establishments/?organization_id=${encodeURIComponent(organizationId)}`, { method: "POST", body: JSON.stringify(body) }),
  updateEstablishment: (id: string, body: Record<string, unknown>) => request<EstablishmentRecord>(`/api/establishments/${id}/`, { method: "PATCH", body: JSON.stringify(body) }),
  setEstablishmentActive: (id: string, active: boolean) => request<{ detail: string }>(`/api/establishments/${id}/${active ? "activate" : "deactivate"}/`, { method: "POST", body: "{}" }),
  establishmentSettings: (id: string, signal?: AbortSignal) => request<EstablishmentSettings>(`/api/establishments/${id}/settings/`, { signal }),
  updateEstablishmentSettings: (id: string, body: FormData | Record<string, unknown>) => request<EstablishmentSettings>(`/api/establishments/${id}/settings/`, { method: "PATCH", body: body instanceof FormData ? body : JSON.stringify(body) }),
  notificationPreferences: (signal?: AbortSignal) => request<Paginated<NotificationPreference>>("/api/notifications/preferences/", { signal }),
  createNotificationPreference: (body: { channel: string; enabled: boolean }) => request<NotificationPreference>("/api/notifications/preferences/", { method: "POST", body: JSON.stringify(body) }),
  updateNotificationPreference: (id: string, body: { enabled: boolean }) => request<NotificationPreference>(`/api/notifications/preferences/${id}/`, { method: "PATCH", body: JSON.stringify(body) }),
  notificationProviders: (signal?: AbortSignal) => request<Paginated<NotificationProvider>>("/api/notifications/providers/", { signal }),
  communicationSettings: (signal?: AbortSignal) => request<{ results: CommunicationSettings[] }>("/api/notifications/communications/", { signal }),
  saveCommunicationSettings: (body: { organization_id: string; channel: CommunicationChannel; configuration: Record<string, string | number>; is_active: boolean; secret?: string; clear_secret?: boolean }) => request<CommunicationSettings>("/api/notifications/communications/", { method: "PATCH", body: JSON.stringify(body) }),
  testCommunication: (body: CommunicationTestInput) => request<CommunicationSettings>("/api/notifications/communications/test/", { method: "POST", body: JSON.stringify(body) }),
  notificationEstablishmentSettings: (signal?: AbortSignal) => request<{ results: NotificationEstablishmentSettings[] }>("/api/notifications/establishment-settings/", { signal }),
  saveNotificationEstablishmentSettings: (body: { establishment_id: string; is_enabled?: boolean; default_language?: "fr" | "en" }) => request<NotificationEstablishmentSettings>("/api/notifications/establishment-settings/", { method: "PATCH", body: JSON.stringify(body) }),
  notificationTemplates: (organizationId: string, signal?: AbortSignal) => request<Paginated<MessageTemplateRecord>>(`/api/notifications/templates/?organization_id=${encodeURIComponent(organizationId)}`, { signal }),
  createNotificationTemplate: (body: MessageTemplateInput) => request<MessageTemplateRecord>("/api/notifications/templates/", { method: "POST", body: JSON.stringify(body) }),
  deleteNotificationTemplate: (id: string) => request<null>(`/api/notifications/templates/${id}/`, { method: "DELETE" }),
  updateNotificationTemplate: (id: string, body: Partial<MessageTemplateInput>) => request<MessageTemplateRecord>(`/api/notifications/templates/${id}/`, { method: "PATCH", body: JSON.stringify(body) }),
  previewNotificationTemplate: (body: Omit<MessageTemplateInput, "code" | "is_active" | "subject" | "body">) => request<MessageTemplatePreview>("/api/notifications/templates/preview/", { method: "POST", body: JSON.stringify(body) }),
  notificationAutomationRules: (establishmentId: string, signal?: AbortSignal) => request<Paginated<NotificationAutomationRule>>(`/api/notifications/automations/?establishment_id=${encodeURIComponent(establishmentId)}`, { signal }),
  createNotificationAutomationRule: (body: { establishment_id: string; event_type: NotificationEventType; channel: CommunicationChannel; template: string; enabled: boolean; lead_days: number; lead_minutes: number }) => request<NotificationAutomationRule>("/api/notifications/automations/", { method: "POST", body: JSON.stringify(body) }),
  updateNotificationAutomationRule: (id: number, body: Partial<Pick<NotificationAutomationRule, "enabled" | "template" | "lead_days" | "lead_minutes">>) => request<NotificationAutomationRule>(`/api/notifications/automations/${id}/`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteNotificationAutomationRule: (id: number) => request<null>(`/api/notifications/automations/${id}/`, { method: "DELETE" }),
  notificationDeliveries: (establishmentId: string, page = 1, signal?: AbortSignal) => request<Paginated<NotificationDeliveryRecord>>(`/api/notifications/deliveries/${query({ establishment_id: establishmentId, page })}`, { signal }),
  retryNotificationDelivery: (id: string) => request<NotificationDeliveryRecord>(`/api/notifications/deliveries/${id}/retry/`, { method: "POST", body: "{}" }),
  updateAccount: (id: string, body: { first_name?: string; last_name?: string; phone?: string; default_establishment?: string | null }) => request<AccountRecord & { default_establishment: string | null }>(`/api/accounts/${id}/`, { method: "PATCH", body: JSON.stringify(body) }),
  accounts: (params: Record<string, string | number | null | undefined>, signal?: AbortSignal) => request<Paginated<AccountRecord>>(`/api/accounts/${query(params)}`, { signal }),
  createAccount: (body: { email: string; first_name?: string; last_name?: string; phone?: string; is_active: boolean; assignments: { establishment_id: string; role: string }[] }) => request<{ account: AccountRecord; invitations: Array<{ id: string; establishment_id: string; email: string; role: string; expires_at: string }> }>("/api/accounts/create/", { method: "POST", body: JSON.stringify(body) }),
  accountHistory: (id: string, page = 1, signal?: AbortSignal) => request<Paginated<UserActionEventRecord>>(`/api/accounts/${id}/history/${query({ page })}`, { signal }),
  account: (id: string, signal?: AbortSignal) => request<AccountRecord>(`/api/accounts/${id}/`, { signal }),
  setAccountActive: (id: string, active: boolean) => request<{ detail: string }>(`/api/accounts/${id}/${active ? "activate" : "deactivate"}/`, { method: "POST", body: "{}" }),
  roles: (signal?: AbortSignal) => request<RoleOption[]>("/api/accounts/roles/", { signal }),
  establishmentMembers: (establishmentId: string, page = 1, signal?: AbortSignal) => request<Paginated<EstablishmentMembershipRecord>>(`/api/establishments/${establishmentId}/members/${query({ page })}`, { signal }),
  createEstablishmentMember: (establishmentId: string, body: { email: string; role: string }) => request<EstablishmentMembershipRecord>(`/api/establishments/${establishmentId}/members/`, { method: "POST", body: JSON.stringify(body) }),
  updateEstablishmentMember: (establishmentId: string, memberId: string, body: { role?: string; is_active?: boolean }) => request<EstablishmentMembershipRecord>(`/api/establishments/${establishmentId}/members/${memberId}/`, { method: "PATCH", body: JSON.stringify(body) }),
  removeEstablishmentMember: (establishmentId: string, memberId: string) => request<null>(`/api/establishments/${establishmentId}/members/${memberId}/`, { method: "DELETE" }),
  establishmentInvitations: (establishmentId: string, page = 1, signal?: AbortSignal) => request<Paginated<StaffInvitationRecordWithStatus>>(`/api/establishments/${establishmentId}/invitations/${query({ page })}`, { signal }),
  createEstablishmentInvitation: (establishmentId: string, body: { email: string; first_name?: string; last_name?: string; role: string }) => request<StaffInvitationRecord>(`/api/establishments/${establishmentId}/invitations/`, { method: "POST", body: JSON.stringify(body) }),
  revokeEstablishmentInvitation: (establishmentId: string, invitationId: string) => request<{ detail: string }>(`/api/establishments/${establishmentId}/invitations/${invitationId}/revoke/`, { method: "POST", body: "{}" }),
  resendEstablishmentInvitation: (establishmentId: string, invitationId: string) => request<StaffInvitationRecordWithStatus>(`/api/establishments/${establishmentId}/invitations/${invitationId}/resend/`, { method: "POST", body: "{}" }),
  changePassword: (body: { current_password: string; new_password: string }) => request<{ detail: string }>("/api/auth/change-password/", { method: "POST", body: JSON.stringify(body) }),
};
