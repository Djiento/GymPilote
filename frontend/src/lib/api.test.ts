import { beforeEach, describe, expect, it, vi } from "vitest";
import { api, ensureCsrf, request, setCsrfToken } from "@/lib/api";

describe("client API", () => {
  beforeEach(() => { setCsrfToken(null); });
  it("loads the CSRF token without a write header", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ csrfToken: "csrf-value" }), { status: 200, headers: { "content-type": "application/json" } }));
    expect(await ensureCsrf()).toBe("csrf-value");
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ credentials: "same-origin", method: "GET" });
    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).has("X-CSRFToken")).toBe(false);
  });
  it("requests installation status on the same-origin Django API path", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ initialized: false }), { status: 200, headers: { "content-type": "application/json" } }));
    expect(await api.initialSetupStatus()).toEqual({ initialized: false });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/auth/initial-setup/status/");
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ credentials: "same-origin", cache: "no-store" });
  });
  it("sends the in-memory CSRF token on a mutating request", async () => {
    setCsrfToken("csrf-value");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ ok: true }), { status: 200, headers: { "content-type": "application/json" } }));
    await request("/api/example/", { method: "POST", body: JSON.stringify({ name: "Awa" }) });
    const headers = new Headers(fetchMock.mock.calls[0][1]?.headers);
    expect(headers.get("X-CSRFToken")).toBe("csrf-value");
    expect(headers.get("Content-Type")).toBe("application/json");
  });
  it("uses the Django session routes and accepts the rotated login CSRF token", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify({ csrfToken: "csrf-before-login" }), { status: 200, headers: { "content-type": "application/json" } }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: "user-id", email: "awa@example.com", first_name: "Awa", last_name: "", phone: "", is_active: true, created_at: "2026-12-07T10:00:00Z", last_login: null, csrfToken: "csrf-after-login" }), { status: 200, headers: { "content-type": "application/json" } }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: "user-id", email: "awa@example.com", first_name: "Awa", last_name: "", phone: "", is_active: true, created_at: "2026-12-07T10:00:00Z", last_login: null, organizations: [], establishments: [], roles: [], permissions: [], active_establishment_id: null }), { status: 200, headers: { "content-type": "application/json" } }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ detail: "Déconnexion réussie." }), { status: 200, headers: { "content-type": "application/json" } }));

    const login = await api.login("awa@example.com", "correct-password");
    expect(login.csrfToken).toBe("csrf-after-login");
    const loginHeaders = new Headers(fetchMock.mock.calls[1][1]?.headers);
    expect(fetchMock.mock.calls[1][0]).toBe("/api/auth/login/");
    expect(loginHeaders.get("X-CSRFToken")).toBe("csrf-before-login");
    expect((await api.me()).email).toBe("awa@example.com");
    await api.logout();
    expect(fetchMock.mock.calls[3][0]).toBe("/api/auth/logout/");
    expect(new Headers(fetchMock.mock.calls[3][1]?.headers).get("X-CSRFToken")).toBe("csrf-after-login");
  });
  it("turns validation responses into readable API errors", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ email: ["Adresse invalide."] }), { status: 400, headers: { "content-type": "application/json" } }));
    await expect(request("/api/auth/login/", { method: "POST", body: "{}" })).rejects.toMatchObject({ status: 400, message: "Adresse invalide." });
  });
  it.each([404, 500, 502])("preserves backend HTTP %i errors", async (status) => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ detail: `Erreur ${status}` }), { status, headers: { "content-type": "application/json" } }));
    await expect(api.initialSetupStatus()).rejects.toMatchObject({ status, message: `Erreur ${status}` });
  });
  it("reports a network failure separately from an HTTP response", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(api.initialSetupStatus()).rejects.toMatchObject({ status: 0, message: "Connexion au serveur impossible. Vérifiez le réseau local et réessayez." });
  });
  it.each([401, 403])("preserves HTTP %i for the session and permission handlers", async (status) => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ detail: "Accès refusé." }), { status, headers: { "content-type": "application/json" } }));
    await expect(request("/api/auth/me/")).rejects.toMatchObject({ status, message: "Accès refusé." });
  });
  it("uses the real backend establishment selection route", async () => {
    setCsrfToken("csrf-value");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ active_establishment_id: "site-id" }), { status: 200, headers: { "content-type": "application/json" } }));
    await api.selectEstablishment("site-id");
    expect(fetchMock.mock.calls[0][0]).toBe("/api/auth/active-establishment/");
    expect(fetchMock.mock.calls[0][1]?.body).toBe(JSON.stringify({ establishment_id: "site-id" }));
  });
});
