import { describe, expect, it } from "vitest";
import { hasAnyPermission, hasPermission } from "@/lib/permissions";
import type { CurrentUser } from "@/types/auth";

const user = { permissions: ["view_client", "manage_members"] } as CurrentUser;
describe("permissions frontend", () => {
  it("matches only permissions returned by the API", () => { expect(hasPermission(user, "view_client")).toBe(true); expect(hasPermission(user, "manage_users")).toBe(false); });
  it("allows a section when any required permission is present", () => { expect(hasAnyPermission(user, ["view_payment", "manage_members"])).toBe(true); expect(hasAnyPermission(user, ["manage_users"])).toBe(false); });
  it("keeps navigation items without a required permission visible", () => { expect(hasAnyPermission(user, [])).toBe(true); });
});
