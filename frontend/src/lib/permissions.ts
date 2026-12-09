import type { CurrentUser } from "@/types/auth";

export function hasPermission(user: CurrentUser | null | undefined, permission: string) {
  return Boolean(user && (user.roles?.includes("OWNER") || user.permissions?.includes(permission)));
}

export function hasAnyPermission(user: CurrentUser | null | undefined, permissions: string[] = []) {
  return permissions.length === 0 || permissions.some((permission) => hasPermission(user, permission));
}
