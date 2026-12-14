import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { PortalPage } from "@/features/portal/portal-page";
import { portalApi } from "@/lib/portal-api";

vi.mock("@/hooks/use-session", () => ({ useSession: () => ({ user: { id: "client-account" } }) }));
vi.mock("@/lib/portal-api", () => ({ portalApi: { dashboard: vi.fn() } }));
vi.mock("@/lib/operations-api", () => ({ operationsApi: { notifications: vi.fn(), markRead: vi.fn() } }));

function renderPortal() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}><PortalPage section="dashboard" /></QueryClientProvider>);
}

describe("client portal dashboard", () => {
  afterEach(() => cleanup());

  it("shows the authenticated member's actual summary", async () => {
    vi.mocked(portalApi.dashboard).mockResolvedValue({
      profile: { id: "member-a", code: "CLI-A", first_name: "Awa", last_name: "Mensah", birth_date: null, sex: "", phone: "", secondary_phone: "", email: "", account_email: "awa@example.test", address: "", city: "", country: "", profile_photo: null, status: "ACTIVE", establishments: [] },
      active_subscription: null,
      recent_payments: [],
      recent_attendance: [],
      upcoming_sessions: [],
      training_summary: { active_assignments_count: 0, workout_count: 0, latest_workout: null },
      unread_notifications: 2,
    });
    renderPortal();
    expect(await screen.findByText("Awa Mensah")).toBeTruthy();
    expect(screen.getByText("Aucun abonnement actif ou suspendu.")).toBeTruthy();
    expect(screen.getByText("Aucune séance à venir")).toBeTruthy();
    expect(screen.getByText("Aucun entraînement enregistré.")).toBeTruthy();
    expect(screen.getByText("2")).toBeTruthy();
  });

  it("surfaces API failures instead of fabricating a dashboard", async () => {
    vi.mocked(portalApi.dashboard).mockRejectedValue(new Error("Erreur de connexion"));
    renderPortal();
    expect(await screen.findByText("Votre espace est indisponible")).toBeTruthy();
    expect(screen.getByText("Erreur de connexion")).toBeTruthy();
  });
});
