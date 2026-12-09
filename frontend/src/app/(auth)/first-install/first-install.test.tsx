import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import FirstInstallPage from "@/app/(auth)/first-install/page";

const { replace } = vi.hoisted(() => ({ replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }) }));

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

function renderPage() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}><FirstInstallPage /></QueryClientProvider>);
}

afterEach(() => { cleanup(); vi.restoreAllMocks(); replace.mockReset(); });

describe("première installation", () => {
  it("ne rend pas le formulaire et redirige quand l’installation est déjà configurée", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ initialized: true }));
    renderPage();
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/login"));
    expect(screen.queryByRole("button", { name: "Créer le propriétaire" })).toBeNull();
  });

  it("crée le propriétaire via l’API, transmet CSRF et redirige vers le tableau de bord", async () => {
    const currentUser = {
      id: "owner-id", email: "awa@example.test", first_name: "Awa", last_name: "Mensah", phone: "", is_active: true,
      created_at: "2026-12-08T12:00:00Z", last_login: null, organizations: [{ id: "org-id", name: "Fitness Group" }],
      establishments: [{ id: "site-id", name: "Gym Cotonou", code: "GYM", organization_id: "org-id", organization_name: "Fitness Group", role: "OWNER", permissions: [] }],
      roles: ["OWNER"], permissions: [], active_establishment_id: "site-id",
    };
    const fetchMock = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json({ initialized: false }))
      .mockResolvedValueOnce(json({ csrfToken: "csrf-before" }))
      .mockResolvedValueOnce(json({ account: { id: "owner-id", email: currentUser.email }, active_establishment_id: "site-id", csrfToken: "csrf-after" }, 201))
      .mockResolvedValueOnce(json(currentUser));
    renderPage();

    fireEvent.change(await screen.findByLabelText("Nom complet"), { target: { value: "Awa Mensah" } });
    fireEvent.change(screen.getByLabelText("Adresse e-mail"), { target: { value: "awa@example.test" } });
    fireEvent.change(screen.getByLabelText("Mot de passe", { selector: "input" }), { target: { value: "Strong-Gym-Password-2026!" } });
    fireEvent.change(screen.getByLabelText("Confirmer le mot de passe", { selector: "input" }), { target: { value: "Strong-Gym-Password-2026!" } });
    fireEvent.change(screen.getByLabelText("Nom de l’organisation"), { target: { value: "Fitness Group" } });
    fireEvent.change(screen.getByLabelText("Nom de l’établissement"), { target: { value: "Gym Cotonou" } });
    fireEvent.click(screen.getByRole("button", { name: "Créer le propriétaire" }));

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    const setupCall = fetchMock.mock.calls.find(([url]) => url === "/api/auth/initial-setup/");
    expect(setupCall).toBeDefined();
    expect(new Headers(setupCall?.[1]?.headers).get("X-CSRFToken")).toBe("csrf-before");
    expect(JSON.parse(String(setupCall?.[1]?.body))).toMatchObject({
      full_name: "Awa Mensah", email: "awa@example.test", organization_name: "Fitness Group", establishment_name: "Gym Cotonou",
    });
    expect(JSON.parse(String(setupCall?.[1]?.body))).not.toHaveProperty("role");
    expect(fetchMock.mock.calls.find(([url]) => url === "/api/auth/me/")).toBeDefined();
  });
});
