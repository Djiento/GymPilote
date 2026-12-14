import { beforeEach, describe, expect, it, vi } from "vitest";
import { setCsrfToken } from "@/lib/api";
import { portalApi } from "@/lib/portal-api";

const json = (payload: unknown, status = 200) => new Response(JSON.stringify(payload), { status, headers: { "content-type": "application/json" } });

describe("portal API", () => {
  beforeEach(() => setCsrfToken("portal-csrf"));

  it("uses account-derived self routes without accepting client identifiers", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ results: [], count: 0, next: null, previous: null }));
    await portalApi.subscriptions(2);
    await portalApi.payments(1);
    await portalApi.attendance(3);
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/portal/subscriptions/?page=2",
      "/api/portal/payments/?page=1",
      "/api/portal/attendance/?page=3",
    ]);
    expect(fetchMock.mock.calls.every(([url]) => !String(url).includes("client_id"))).toBe(true);
  });

  it("keeps profile updates on the authenticated self endpoint with CSRF", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ id: "self-id" }));
    await portalApi.updateProfile({ first_name: "Awa" });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/portal/profile/");
    expect(fetchMock.mock.calls[0][1]?.method).toBe("PATCH");
    expect(fetchMock.mock.calls[0][1]?.body).toBe(JSON.stringify({ first_name: "Awa" }));
    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get("X-CSRFToken")).toBe("portal-csrf");
  });

  it("reads and updates communication preferences through the current client account", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ preferred_language: "en" }));
    await portalApi.notificationPreferences();
    await portalApi.updateNotificationPreferences({ preferred_language: "en", promotional_enabled: true });
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/notifications/client-preferences/",
      "/api/notifications/client-preferences/",
    ]);
    expect(fetchMock.mock.calls[1][1]?.method).toBe("PATCH");
    expect(fetchMock.mock.calls[1][1]?.body).toBe(JSON.stringify({ preferred_language: "en", promotional_enabled: true }));
  });

  it("submits bookings only with a session id and relies on backend status", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ id: "registration", status: "WAITLISTED" }, 201));
    const result = await portalApi.book("session-id");
    expect(result.status).toBe("WAITLISTED");
    expect(fetchMock.mock.calls[0][0]).toBe("/api/portal/bookings/create/");
    expect(fetchMock.mock.calls[0][1]?.body).toBe(JSON.stringify({ session_id: "session-id" }));
  });

  it("uses personal training, nutrition and notification routes", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ results: [], count: 0, next: null, previous: null }));
    await portalApi.training(1);
    await portalApi.workouts(1);
    await portalApi.nutrition(1);
    await portalApi.diary(1);
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/portal/training/assignments/?page=1",
      "/api/portal/training/workouts/?page=1",
      "/api/portal/nutrition/assignments/?page=1",
      "/api/portal/nutrition/diary/?page=1",
    ]);
  });
});
