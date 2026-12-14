import { afterEach, describe, expect, it, vi } from "vitest";
import { periodBounds, previousPeriod, reportCsv, reportingApi } from "@/lib/reporting-api";

describe("reporting period and export helpers", () => {
  afterEach(() => vi.restoreAllMocks());
  it("resolves calendar presets and leap-year quarter starts", () => {
    const now = new Date(2024, 2, 1, 12);
    expect(periodBounds("this_week", "", "", now)).toEqual({ start: "2024-02-26", end: "2024-03-01" });
    expect(periodBounds("this_quarter", "", "", now)).toEqual({ start: "2024-01-01", end: "2024-03-01" });
  });

  it("rejects invalid custom bounds and finds an equal-length previous period", () => {
    expect(periodBounds("custom", "2026-02-02", "2026-02-01")).toEqual({ start: "", end: "" });
    expect(previousPeriod({ start: "2026-02-01", end: "2026-02-07" })).toEqual({ start: "2026-01-25", end: "2026-01-31" });
  });

  it("exports quoted CSV and neutralizes spreadsheet formulas", () => {
    const csv = reportCsv([{ metric: "=HYPERLINK(\"x\")", amount: "120.00", currency: "XOF" }]);
    expect(csv).toContain("'=HYPERLINK");
    expect(csv).toContain("\"120.00\"");
  });

  it("sends establishment and selected bounds to the permission scoped finance API", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ revenue_by_currency: [] }), { status: 200, headers: { "content-type": "application/json" } }));
    await reportingApi.financialDashboard("site-42", { start: "2026-03-01", end: "2026-03-31" });
    expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/financial-reports/dashboard/?establishment_id=site-42&period=custom&start=2026-03-01&end=2026-03-31");
  });

  it("turns an HTML response from a financial report into a safe API error", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response("<html><body>TypeError: private traceback</body></html>", {
        status: 500,
        headers: { "content-type": "text/html" },
      }),
    );

    await expect(
      reportingApi.financialPayments("site-42", {
        start: "2026-03-01",
        end: "2026-03-31",
      }),
    ).rejects.toMatchObject({
      status: 500,
      message: "Une erreur est survenue sur le serveur. Réessayez plus tard.",
    });
  });
});
