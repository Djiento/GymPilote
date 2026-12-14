import { afterEach, describe, expect, it, vi } from "vitest";
import { domainApi } from "@/lib/domain-api";
import { setCsrfToken } from "@/lib/api";

describe("domain API contracts", () => {
  afterEach(() => { vi.restoreAllMocks(); setCsrfToken(null); });

  it("uses the backend subscription filter for a client history", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ count: 0, next: null, previous: null, results: [] }), { headers: { "content-type": "application/json" } }));
    await domainApi.clientSubscriptions("client-uuid");
    expect(fetchMock.mock.calls[0][0]).toBe("/api/subscriptions/?client_id=client-uuid");
  });

  it("posts attendance checks with the Django session and CSRF contract", async () => {
    setCsrfToken("csrf-test");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ allowed: true, reason: "OK", message: "Accès autorisé" }), { headers: { "content-type": "application/json" } }));
    await domainApi.checkAccess({ establishment_id: "site-id", client_id: "client-id", method: "MANUAL" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/attendance/check-access/");
    expect(init?.credentials).toBe("same-origin");
    expect(new Headers(init?.headers).get("X-CSRFToken")).toBe("csrf-test");
    expect(JSON.parse(String(init?.body))).toEqual({ establishment_id: "site-id", client_id: "client-id", method: "MANUAL" });
  });

  it("sends anomaly period filters to the existing backend report", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ count: 0, next: null, previous: null, results: [] }), { headers: { "content-type": "application/json" } }));
    await domainApi.attendanceAnomalies({ establishment_id: "site-id", start_date: "2026-12-01", end_date: "2026-12-08" });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/attendance/anomalies/?establishment_id=site-id&start_date=2026-12-01&end_date=2026-12-08");
  });

  it("uses the documented cash summary route and sends counted amounts to the server", async () => {
    setCsrfToken("csrf-test");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ status: "CLOSED" }), { headers: { "content-type": "application/json" } }));
    await domainApi.closeCashSession("session-id", { counted_amount: "42000", comment: "Comptage" });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/cash-sessions/session-id/close/");
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({ counted_amount: "42000", comment: "Comptage" });
  });

  it("creates a payment only through the payment endpoint", async () => {
    setCsrfToken("csrf-test");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ status: "PENDING" }), { headers: { "content-type": "application/json" } }));
    await domainApi.createPayment({ establishment_id: "site", client_id: "client", payment_method_code: "CASH", amount: "5.00", currency: "XOF" });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/payments/");
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body)).currency).toBe("XOF");
  });

  it("uses the existing training and nutrition API routes", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ count: 0, next: null, previous: null, results: [] }), { headers: { "content-type": "application/json" } }));
    await domainApi.trainingDashboard({ establishment_id: "site-id" });
    await domainApi.trainingPrograms();
    await domainApi.nutritionPrograms();
    await domainApi.memberFoodDiary("member-id", { start_date: "2026-12-01" });
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/training/dashboard/?establishment_id=site-id",
      "/api/training/programs/",
      "/api/training/nutrition-programs/",
      "/api/training/members/member-id/food-diary/?start_date=2026-12-01",
    ]);
  });

  it("loads a coach profile and availability through the existing detail routes", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ id: "coach-id" }), { headers: { "content-type": "application/json" } }));
    await domainApi.coach("coach-id");
    await domainApi.coachAvailability("coach-id", "site-id");
    await domainApi.coachMembers("coach-id", "site-id", undefined, 2);
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/training/coaches/coach-id/",
      "/api/training/coaches/coach-id/availability/?establishment_id=site-id",
      "/api/training/coaches/coach-id/members/?establishment_id=site-id&page=2",
    ]);
  });

  it("sends complete edited program structure and diary consumption corrections", async () => {
    setCsrfToken("csrf-training");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ id: "record-id" }), { headers: { "content-type": "application/json" } }));
    const days = [{ week_number: 1, day_number: 2, title: "Séance B", notes: "Progression", exercises: [{ exercise_id: "exercise-id", position: 1, sets: 4, repetitions: "8", target_load_kg: "25.00" }] }];
    const items = [{ food: "food-id", name: "Avoine", actual_quantity: "40.000", unit: "G", comment: "Pesée corrigée" }];
    await domainApi.updateTrainingProgram("program-id", { name: "Force", days });
    await domainApi.updateFoodDiaryEntry("entry-id", { status: "PARTIALLY_COMPLETED", items });
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/training/programs/program-id/",
      "/api/training/food-diary/entry-id/",
    ]);
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body)).days).toEqual(days);
    expect(JSON.parse(String(fetchMock.mock.calls[1][1]?.body)).items).toEqual(items);
    expect(new Headers(fetchMock.mock.calls[1][1]?.headers).get("X-CSRFToken")).toBe("csrf-training");
  });

  it("sends the existing nutrition template tree to the Django detail endpoint", async () => {
    setCsrfToken("csrf-nutrition");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ id: "nutrition-id" }), { headers: { "content-type": "application/json" } }));
    const weeks = [{ week_number: 1, title: "Semaine adaptée", notes: "", days: [{ day_number: 2, title: "Jour modifié", notes: "", meals: [{ kind: "LUNCH", name: "Déjeuner", position: 1, recommended_time: "12:00", description: "", instructions: "", comments: "", foods: [{ food: "food-id", name_snapshot: "Riz", quantity: "150", unit: "G", comments: "", position: 1, alternatives: [] }] }] }] }];
    await domainApi.updateNutritionProgram("nutrition-id", { name: "Programme ajusté", weeks });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/training/nutrition-programs/nutrition-id/");
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body)).weeks).toEqual(weeks);
    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get("X-CSRFToken")).toBe("csrf-nutrition");
  });

  it("requests member histories by server page and diary period", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ count: 30, next: "?page=2", previous: null, results: [] }), { headers: { "content-type": "application/json" } }));
    await domainApi.memberAssessments("member-id", "site-id", undefined, 2);
    await domainApi.memberGoals("member-id", "site-id", undefined, 3);
    await domainApi.workouts(undefined, { client_id: "member-id", establishment_id: "site-id", page: 2 });
    await domainApi.memberFoodDiary("member-id", { establishment_id: "site-id", page: 2, start_date: "2026-12-01", end_date: "2026-12-08" });
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/training/members/member-id/assessments/?establishment_id=site-id&page=2",
      "/api/training/members/member-id/goals/?establishment_id=site-id&page=3",
      "/api/training/workouts/?client_id=member-id&establishment_id=site-id&page=2",
      "/api/training/members/member-id/food-diary/?establishment_id=site-id&page=2&start_date=2026-12-01&end_date=2026-12-08",
    ]);
  });

  it("posts workout sessions with the Django session and CSRF contract", async () => {
    setCsrfToken("csrf-training");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ id: "session-id" }), { headers: { "content-type": "application/json" } }));
    await domainApi.createTrainingSession({ establishment_id: "site-id", title: "Séance" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/training/sessions/");
    expect(init?.credentials).toBe("same-origin");
    expect(new Headers(init?.headers).get("X-CSRFToken")).toBe("csrf-training");
  });

  it("uses the session detail, participant and attendance endpoints", async () => {
    setCsrfToken("csrf-training");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ id: "registration-id" }), { headers: { "content-type": "application/json" } }));
    await domainApi.updateTrainingSession("session-id", { title: "Séance modifiée" });
    await domainApi.sessionParticipants("session-id");
    await domainApi.trainingSessionAction("session-id", "register", { client_id: "member-id" });
    await domainApi.sessionParticipantAttendance("session-id", "registration-id", true);
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/training/sessions/session-id/",
      "/api/training/sessions/session-id/participants/",
      "/api/training/sessions/session-id/register/",
      "/api/training/sessions/session-id/participants/registration-id/attendance/",
    ]);
    expect(JSON.parse(String(fetchMock.mock.calls[3][1]?.body))).toEqual({ attended: true });
    expect(new Headers(fetchMock.mock.calls[3][1]?.headers).get("X-CSRFToken")).toBe("csrf-training");
  });

  it("sends performed sets to workout and nutrition correction endpoints", async () => {
    setCsrfToken("csrf-training");
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(JSON.stringify({ id: "entry-id" }), { headers: { "content-type": "application/json" } }));
    const workout = { client_id: "member-id", establishment_id: "site-id", performed_at: "2026-12-08T10:00:00Z", exercises: [{ exercise_id: "exercise-id", position: 1, sets: [{ set_number: 1, repetitions: 8, load_kg: "20.00" }] }] };
    await domainApi.createWorkout(workout);
    await domainApi.updateWorkout("workout-id", { member_comment: "Après séance" });
    await domainApi.updateFoodDiaryEntry("entry-id", { status: "NOT_REPORTED" });
    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/training/workouts/",
      "/api/training/workouts/workout-id/",
      "/api/training/food-diary/entry-id/",
    ]);
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual(workout);
  });
});
