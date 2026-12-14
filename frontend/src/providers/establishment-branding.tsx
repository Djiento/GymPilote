"use client";

import { createContext, useContext, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { settingsApi, type EstablishmentSettings } from "@/lib/settings-api";
import { hasPermission } from "@/lib/permissions";
import { useSession } from "@/hooks/use-session";

const BrandingContext = createContext<EstablishmentSettings | null>(null);

export function useEstablishmentBranding() {
  return useContext(BrandingContext);
}

export function EstablishmentBrandingProvider({ children }: { children: React.ReactNode }) {
  const { user } = useSession();
  const establishmentId = user?.active_establishment_id ?? "";
  const canView = hasPermission(user, "view_establishment");
  const settings = useQuery({
    queryKey: ["settings", "establishment", establishmentId],
    queryFn: ({ signal }) => settingsApi.establishmentSettings(establishmentId, signal),
    enabled: Boolean(establishmentId && canView),
  });

  useEffect(() => {
    const root = document.documentElement;
    if (canView && settings.data) {
      root.style.setProperty("--accent", settings.data.primary_color);
      root.style.setProperty("--brand-secondary", settings.data.secondary_color);
    } else {
      root.style.removeProperty("--accent");
      root.style.removeProperty("--brand-secondary");
    }
    return () => {
      root.style.removeProperty("--accent");
      root.style.removeProperty("--brand-secondary");
    };
  }, [canView, establishmentId, settings.data]);

  return <BrandingContext.Provider value={canView ? settings.data ?? null : null}>{children}</BrandingContext.Provider>;
}
