export type ApiErrorPayload = Record<string, unknown> | string | null;

export class ApiError extends Error {
  constructor(public status: number, public payload: ApiErrorPayload, message: string) {
    super(message);
    this.name = "ApiError";
  }
}

let csrfToken: string | null = null;
export function setCsrfToken(token: string | null) { csrfToken = token; }

type LoginResponse = Pick<import("@/types/auth").CurrentUser, "id" | "email" | "first_name" | "last_name" | "phone" | "is_active" | "created_at" | "last_login"> & { csrfToken: string };
export type InitialSetupInput = { full_name: string; email: string; password: string; password_confirmation: string; organization_name: string; establishment_name: string };
export type InitialSetupResponse = { account: Omit<LoginResponse, "csrfToken">; active_establishment_id: string; csrfToken: string };
export const INITIAL_SETUP_STATUS_KEY = ["auth", "initial-setup-status"];

function messageFrom(payload: ApiErrorPayload, fallback: string) {
  if (typeof payload === "string") return payload;
  if (payload && typeof payload === "object") {
    const detail = payload.detail;
    if (typeof detail === "string") return detail;
    for (const value of Object.values(payload)) {
      if (typeof value === "string") return value;
      if (Array.isArray(value) && typeof value[0] === "string") return value[0];
    }
  }
  return fallback;
}

export async function ensureCsrf() {
  const result = await request<{ csrfToken: string }>("/api/auth/csrf/", { method: "GET" }, false);
  setCsrfToken(result.csrfToken);
  return result.csrfToken;
}

export async function request<T>(path: string, init: RequestInit = {}, includeCsrf = true): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  const hasBody = init.body !== undefined && init.body !== null;
  if (hasBody && !(init.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (includeCsrf && !["GET", "HEAD", "OPTIONS", "TRACE"].includes(method)) {
    const token = csrfToken ?? await ensureCsrf();
    headers.set("X-CSRFToken", token);
  }
  let response: Response;
  try {
    response = await fetch(path, { ...init, method, headers, credentials: "same-origin", cache: "no-store" });
  } catch {
    throw new ApiError(0, null, "Connexion au serveur impossible. Vérifiez le réseau local et réessayez.");
  }
  const contentType = response.headers.get("content-type") ?? "";
  const payload = response.status === 204 ? null : contentType.includes("json") ? await response.json().catch(() => null) : await response.text().catch(() => "");
  if (!response.ok) {
    if (response.status === 403 && typeof payload === "object" && payload && "detail" in payload) {
      const detail = String((payload as { detail: unknown }).detail).toLowerCase();
      if (detail.includes("credentials") || detail.includes("authentification") || detail.includes("identifiants")) setCsrfToken(null);
    }
    throw new ApiError(response.status, payload as ApiErrorPayload, messageFrom(payload as ApiErrorPayload, `Erreur serveur (${response.status}).`));
  }
  return payload as T;
}

export const api = {
  initialSetupStatus: (signal?: AbortSignal) => request<{ initialized: boolean }>("/api/auth/initial-setup/status/", { signal }),
  initialSetup: async (body: InitialSetupInput) => {
    await ensureCsrf();
    const result = await request<InitialSetupResponse>("/api/auth/initial-setup/", { method: "POST", body: JSON.stringify(body) });
    setCsrfToken(result.csrfToken);
    return result;
  },
  me: (signal?: AbortSignal) => request<import("@/types/auth").CurrentUser>("/api/auth/me/", { signal }),
  login: async (email: string, password: string) => {
    await ensureCsrf();
    const user = await request<LoginResponse>("/api/auth/login/", { method: "POST", body: JSON.stringify({ email, password }) });
    setCsrfToken(user.csrfToken);
    return user;
  },
  logout: () => request<{ detail: string }>("/api/auth/logout/", { method: "POST", body: "{}" }),
  selectEstablishment: (establishment_id: string) => request<{ active_establishment_id: string }>("/api/auth/active-establishment/", { method: "POST", body: JSON.stringify({ establishment_id }) }),
};
