import { beforeEach, describe, expect, it, vi } from "vitest";
import { setCsrfToken } from "@/lib/api";
import { settingsApi } from "@/lib/settings-api";

const json = (payload: unknown, status = 200) => new Response(JSON.stringify(payload), { status, headers: { "content-type": "application/json" } });

describe("settings API", () => {
  beforeEach(() => { setCsrfToken("csrf-value"); });

  it("uses owner-scoped organization settings routes", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ legal_name: "Gym Group" }));
    await settingsApi.updateOrganizationSettings("organization-id", { legal_name: "Gym Group" });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/organizations/organization-id/settings/");
    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get("X-CSRFToken")).toBe("csrf-value");
  });

  it("forwards the active establishment list page to Django", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ count: 26, next: null, previous: "?page=1", results: [] }));
    await settingsApi.establishments({ page: 2 });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/establishments/?page=2");
  });

  it("submits establishment logos as multipart without overriding its boundary", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ primary_color: "#123456" }));
    const body = new FormData();
    body.set("logo", new File(["image"], "logo.png", { type: "image/png" }));
    body.set("primary_color", "#123456");
    await settingsApi.updateEstablishmentSettings("establishment-id", body);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/establishments/establishment-id/settings/");
    expect(fetchMock.mock.calls[0][1]?.body).toBe(body);
    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).has("Content-Type")).toBe(false);
    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get("X-CSRFToken")).toBe("csrf-value");
  });

  it("keeps personal preferences and password changes on their current-user endpoints", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ id: "preference-id", detail: "Mot de passe modifié." }));
    await settingsApi.createNotificationPreference({ channel: "SMS", enabled: false });
    await settingsApi.changePassword({ current_password: "old", new_password: "new" });
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(["/api/notifications/preferences/", "/api/auth/change-password/"]);
    expect(fetchMock.mock.calls[1][1]?.body).toBe(JSON.stringify({ current_password: "old", new_password: "new" }));
  });

  it("saves communication settings and tests a channel only through the protected Django API", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ status: "TEST_SUCCEEDED" }));
    await settingsApi.saveCommunicationSettings({
      organization_id: "organization-id",
      channel: "SMS",
      configuration: { account_sid: "AC-example", from_number: "+15005550006" },
      secret: "write-only-secret",
      is_active: false,
    });
    await settingsApi.testCommunication({
      organization_id: "organization-id",
      channel: "SMS",
      destination: "+22961000000",
      message: "Test",
    });
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/notifications/communications/",
      "/api/notifications/communications/test/",
    ]);
    expect(fetchMock.mock.calls[0][1]?.method).toBe("PATCH");
    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get("X-CSRFToken")).toBe("csrf-value");
    expect(fetchMock.mock.calls[0][1]?.body).toContain("write-only-secret");
  });

  it("uses the established notification automation routes and paginates history", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ results: [], count: 0, next: null, previous: null }));
    await settingsApi.notificationEstablishmentSettings();
    await settingsApi.notificationTemplates("organization-id");
    await settingsApi.notificationAutomationRules("establishment-id");
    await settingsApi.notificationDeliveries("establishment-id", 2);
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/notifications/establishment-settings/",
      "/api/notifications/templates/?organization_id=organization-id",
      "/api/notifications/automations/?establishment_id=establishment-id",
      "/api/notifications/deliveries/?establishment_id=establishment-id&page=2",
    ]);
  });

  it("uses the existing establishment activation action", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ detail: "Établissement désactivé." }));
    await settingsApi.setEstablishmentActive("establishment-id", false);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/establishments/establishment-id/deactivate/");
    expect(fetchMock.mock.calls[0][1]?.method).toBe("POST");
  });

  it("uses existing account, membership and invitation routes", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ results: [], count: 0, next: null, previous: null }));
    await settingsApi.accounts({ page: 2, search: "awa" });
    await settingsApi.roles();
    await settingsApi.establishmentMembers("establishment-id", 2);
    await settingsApi.establishmentInvitations("establishment-id", 1);
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/accounts/?page=2&search=awa",
      "/api/accounts/roles/",
      "/api/establishments/establishment-id/members/?page=2",
      "/api/establishments/establishment-id/invitations/?page=1",
    ]);
  });

  it("creates an establishment only through the owner-scoped Django route", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ id: "site-id", name: "Nouvelle salle" }));
    await settingsApi.createEstablishment("organization-id", { name: "Nouvelle salle", code: "NOUVELLE" });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/establishments/?organization_id=organization-id");
    expect(fetchMock.mock.calls[0][1]?.method).toBe("POST");
    expect(fetchMock.mock.calls[0][1]?.body).toBe(JSON.stringify({ name: "Nouvelle salle", code: "NOUVELLE" }));
  });

  it("creates direct users with establishment assignments and invitations", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ account: { id: "account-id" }, invitations: [] }));
    await settingsApi.createAccount({
      email: "direct@example.test",
      first_name: "Awa",
      last_name: "Mensah",
      is_active: true,
      assignments: [{ establishment_id: "establishment-id", role: "MANAGER" }],
    });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/accounts/create/");
    expect(fetchMock.mock.calls[0][1]?.method).toBe("POST");
  });

  it("resends an invitation through the existing establishment route", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ id: "new-invitation", status: "PENDING" }));
    await settingsApi.resendEstablishmentInvitation("establishment-id", "invitation-id");
    expect(fetchMock.mock.calls[0][0]).toBe("/api/establishments/establishment-id/invitations/invitation-id/resend/");
  });

  it("surfaces forbidden responses from Django unchanged", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ detail: "Accès refusé." }, 403));
    await expect(settingsApi.establishmentSettings("forbidden-id")).rejects.toMatchObject({ status: 403, message: "Accès refusé." });
  });
});
