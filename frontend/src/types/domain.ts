import type { Paginated } from "@/types/auth";

export type ApiList<T> = Paginated<T> | T[];

export type ClientRecord = {
  id: string; code: string; user?: string | null; first_name: string; last_name: string; birth_date: string | null;
  sex: "FEMALE" | "MALE" | "OTHER" | "UNSPECIFIED" | ""; phone: string; secondary_phone: string;
  email: string; address: string; city: string; country: string; profile_photo: string | null;
  profession: string; internal_notes?: string; status: "ACTIVE" | "INACTIVE" | "BLOCKED" | "ARCHIVED";
  establishments: { establishment_id: string; name: string; code: string; is_active: boolean; joined_at: string; note: string }[];
  created_at: string; updated_at: string; possible_duplicates?: unknown[];
};

export type SubscriptionRecord = {
  id: string; number: string; organization_id: string; client_id: string; client_name: string;
  plan: string; plan_name_snapshot: string; plan_code_snapshot: string; establishment_id: string;
  establishment_name: string; start_date: string; end_date: string; original_amount: string;
  currency: string; discount_amount: string; amount_due: string; discount_reason: string;
  status: "PENDING_PAYMENT" | "SCHEDULED" | "ACTIVE" | "PAUSED" | "SUSPENDED" | "EXPIRED" | "CANCELLED";
  current_pause: { id: string; reason: string; planned_resume_date: string | null } | null;
  notes?: string;
};
export type SubscriptionEvent = { id: string; event_type: string; occurred_at: string; actor_name: string | null; reason: string; old_values: Record<string, unknown>; new_values: Record<string, unknown> };

export type SubscriptionPlan = {
  id: string; organization: string; name: string; code: string; description: string;
  duration_value: number; duration_unit: "DAYS" | "WEEKS" | "MONTHS" | "YEARS";
  benefits: string[]; allow_pause: boolean; is_active: boolean;
};
export type PlanPrice = { id: string; establishment_id: string; amount: string; currency: string; valid_from: string; valid_until: string | null; is_active: boolean };

export type PaymentRecord = {
  id: string; organization: string; establishment: string; client: string; client_name: string;
  reference: string; amount: string; currency: string; payment_method: string;
  payment_method_code: string; payment_method_name: string; status: "PENDING" | "CONFIRMED" | "FAILED" | "CANCELLED" | "PARTIALLY_REFUNDED" | "REFUNDED";
  provider_reference: string; provider_transaction_id: string; customer_phone: string;
  description: string; created_at: string; cash_session: string | null;
  allocations: { id: string; subscription: string; amount: string; currency: string }[];
};
export type PaymentMethod = { id: number; code: string; name: string; is_active: boolean; requires_reference: boolean; establishment_active?: boolean };
export type RefundRecord = { id: string; establishment: string; payment: string; payment_reference: string; cash_session: string | null; reference: string; amount: string; currency: string; reason: string; provider_reference: string; status: "PENDING" | "CONFIRMED" | "FAILED" | "CANCELLED"; created_at: string };
export type CashRegister = { id: string; organization: string; establishment: string; name: string; code: string; currency: string; description: string; is_active: boolean };
export type CashSession = { id: string; organization: string; establishment: string; cash_register: string; cash_register_name: string; opened_by: string; opened_at: string; opening_amount: string; opening_comment: string; status: "OPEN" | "CLOSED"; closed_at: string | null; theoretical_amount: string | null; counted_amount: string | null; variance: string | null; closing_comment: string };
export type CashSummary = { opening_amount: string; total_in: string; total_out: string; theoretical_amount: string; currency: string; status: "OPEN" | "CLOSED" };
export type CashMovement = { id: string; cash_register: string; session: string; movement_type: string; amount: string; currency: string; reference: string; description: string; created_by: string; created_at: string };

export type MemberSearchResult = {
  id: string; code: string; first_name: string; last_name: string; profile_photo: string | null;
  status: string; subscription_status: string | null; subscription_end_date: string | null;
  currently_present: boolean; access_allowed: boolean; access_reason: string; access_message: string;
};
export type AttendanceRecord = { id: string; establishment_id: string; establishment_name: string; client_id: string; client_code: string; client_first_name: string; client_last_name: string; checked_in_at: string; checked_out_at: string | null; status: string; entry_method: string; is_exceptional: boolean; exceptional_reason: string; comment: string };
export type AccessDecision = { allowed: boolean; idempotent_replay?: boolean; reason: string; message: string; attendance: AttendanceRecord | null; attempt?: unknown };

export function listResults<T>(data: ApiList<T> | undefined): T[] { return Array.isArray(data) ? data : data?.results ?? []; }
export function listCount<T>(data: ApiList<T> | undefined): number { return Array.isArray(data) ? data.length : data?.count ?? 0; }
