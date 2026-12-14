import { afterEach, describe, expect, it, vi } from "vitest";
import { operationsApi } from "@/lib/operations-api";
import { setCsrfToken } from "@/lib/api";

describe("operationsApi", () => {
  afterEach(() => { vi.restoreAllMocks(); setCsrfToken(null); });

  it("passe les bornes de dates au rapport Django", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ revenue: "1250.00", currency: "XOF" }), { status: 200, headers: { "content-type": "application/json" } }));
    await operationsApi.salesReport({ establishment_id: "site-1", start_date: "2026-01-01", end_date: "2026-01-31" });
    expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/sales/reports/?establishment_id=site-1&start_date=2026-01-01&end_date=2026-01-31");
  });

  it("relance par l’action retry du backend", async () => {
    setCsrfToken("test-csrf");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ id: "delivery-1", status: "PENDING" }), { status: 200, headers: { "content-type": "application/json" } }));
    await operationsApi.retryDelivery("delivery-1");
    expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/notifications/deliveries/delivery-1/retry/");
    expect((fetchMock.mock.calls[0]?.[1] as RequestInit).method).toBe("POST");
  });
});
