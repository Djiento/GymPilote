"use client";

import { useSession } from "@/hooks/use-session";
import { hasAnyPermission } from "@/lib/permissions";
import { ErrorState, LoadingState } from "@/components/ui/states";

export function PermissionGate({ permissions, children }: { permissions?: string[]; children: React.ReactNode }) {
  const { user, isLoading } = useSession();
  if (isLoading) return <LoadingState />;
  if (!user) return <ErrorState title="Connexion requise" detail="Connectez-vous pour accéder à cette page." />;
  if (!user.roles.includes("OWNER") && !hasAnyPermission(user, permissions)) return <ErrorState title="Accès refusé" detail="Votre rôle ne permet pas d’accéder à cette fonctionnalité." />;
  return <>{children}</>;
}
