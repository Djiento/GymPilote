import { request } from "@/lib/api";
import type { ApiList } from "@/types/domain";
import type { TrainingSession, SessionRegistration, WorkoutLog } from "@/types/training";

export type PortalEstablishment = {
  id: string;
  name: string;
  display_name: string;
  primary_color: string;
  secondary_color: string;
  logo_url: string | null;
};

export type PortalProfile = {
  id: string;
  code: string;
  first_name: string;
  last_name: string;
  birth_date: string | null;
  sex: string;
  phone: string;
  secondary_phone: string;
  email: string;
  account_email: string;
  address: string;
  city: string;
  country: string;
  profile_photo: string | null;
  status: string;
  establishments: PortalEstablishment[];
};
export type ClientNotificationPreferences = {
  preferred_language: "" | "fr" | "en";
  email_enabled: boolean;
  sms_enabled: boolean;
  whatsapp_enabled: boolean;
  transactional_enabled: boolean;
  reminders_enabled: boolean;
  promotional_enabled: boolean;
  promotional_consent_at: string | null;
};

export type PortalSubscription = {
  id: string;
  number: string;
  plan_name_snapshot: string;
  plan_code_snapshot: string;
  duration_value_snapshot: number;
  duration_unit_snapshot: string;
  start_date: string;
  end_date: string;
  original_amount: string;
  discount_amount: string;
  amount_due: string;
  currency: string;
  status: string;
  subscribed_at: string;
  establishment_name: string;
  days_remaining: number;
  current_pause: { start_date: string; planned_resume_date: string | null; reason: string } | null;
};

export type PortalRefund = { id: string; reference: string; amount: string; currency: string; status: string; reason: string; created_at: string };
export type PortalPayment = { id: string; reference: string; amount: string; currency: string; status: string; description: string; payment_method_name: string; created_at: string; confirmed_at: string | null; refunds: PortalRefund[] };
export type PortalAttendance = { id: string; checked_in_at: string; checked_out_at: string | null; status: string; establishment_name: string };
export type PortalUpcomingSession = {
  id: string;
  session_id: string;
  title: string;
  starts_at: string;
  ends_at: string;
  room: string;
  status: string;
  registration_status: string;
  waitlist_position: number | null;
  establishment_name: string;
  coach_name: string;
};
export type PortalTrainingSummary = {
  active_assignments_count: number;
  workout_count: number;
  latest_workout: {
    id: string;
    performed_at: string;
    status: string;
    perceived_difficulty: number | null;
    session_title: string | null;
  } | null;
};
export type PortalDashboard = {
  profile: PortalProfile;
  active_subscription: PortalSubscription | null;
  recent_payments: PortalPayment[];
  recent_attendance: PortalAttendance[];
  upcoming_sessions: PortalUpcomingSession[];
  training_summary: PortalTrainingSummary;
  unread_notifications: number;
};
export type PortalBooking = TrainingSession & { establishment_name: string; coach_name: string; booked_count: number; registration: SessionRegistration | null };
export type PortalTrainingAssignment = { id: string; start_date: string; planned_end_date: string | null; individual_goal: string; comments: string; status: string; coach_name: string; establishment_name: string; program: Record<string, unknown> };
export type PortalNutritionAssignment = { id: string; starts_on: string; ends_on: string | null; individual_goal: string; observations: string; status: string; coach_name: string; establishment_name: string; program: Record<string, unknown> };
export type PortalDiaryEntry = { id: string; meal_date: string; consumed_at: string | null; meal_name: string; status: string; member_comment: string; coach_observation: string; items: { id: string; name: string; actual_quantity: string | null; unit: string; comment: string }[] };

const page = <T,>(path: string, number: number, signal?: AbortSignal) => request<ApiList<T>>(`${path}?page=${number}`, { signal });

export const portalApi = {
  dashboard: (signal?: AbortSignal) => request<PortalDashboard>("/api/portal/dashboard/", { signal }),
  profile: (signal?: AbortSignal) => request<PortalProfile>("/api/portal/profile/", { signal }),
  updateProfile: (body: Partial<Pick<PortalProfile, "first_name" | "last_name" | "birth_date" | "sex" | "phone" | "secondary_phone" | "email" | "address" | "city" | "country">>) => request<PortalProfile>("/api/portal/profile/", { method: "PATCH", body: JSON.stringify(body) }),
  notificationPreferences: (signal?: AbortSignal) => request<ClientNotificationPreferences>("/api/notifications/client-preferences/", { signal }),
  updateNotificationPreferences: (body: Partial<Omit<ClientNotificationPreferences, "promotional_consent_at">>) => request<ClientNotificationPreferences>("/api/notifications/client-preferences/", { method: "PATCH", body: JSON.stringify(body) }),
  subscriptions: (number: number, signal?: AbortSignal) => page<PortalSubscription>("/api/portal/subscriptions/", number, signal),
  subscription: (id: string, signal?: AbortSignal) => request<PortalSubscription>(`/api/portal/subscriptions/${id}/`, { signal }),
  payments: (number: number, signal?: AbortSignal) => page<PortalPayment>("/api/portal/payments/", number, signal),
  payment: (id: string, signal?: AbortSignal) => request<PortalPayment>(`/api/portal/payments/${id}/`, { signal }),
  attendance: (number: number, signal?: AbortSignal) => page<PortalAttendance>("/api/portal/attendance/", number, signal),
  bookings: (number: number, signal?: AbortSignal) => page<PortalBooking>("/api/portal/bookings/", number, signal),
  book: (session_id: string) => request<SessionRegistration>("/api/portal/bookings/create/", { method: "POST", body: JSON.stringify({ session_id }) }),
  cancelBooking: (session_id: string) => request<SessionRegistration>(`/api/portal/bookings/${session_id}/cancel/`, { method: "POST", body: "{}" }),
  training: (number: number, signal?: AbortSignal) => page<PortalTrainingAssignment>("/api/portal/training/assignments/", number, signal),
  workouts: (number: number, signal?: AbortSignal) => page<WorkoutLog>("/api/portal/training/workouts/", number, signal),
  nutrition: (number: number, signal?: AbortSignal) => page<PortalNutritionAssignment>("/api/portal/nutrition/assignments/", number, signal),
  diary: (number: number, signal?: AbortSignal) => page<PortalDiaryEntry>("/api/portal/nutrition/diary/", number, signal),
};
