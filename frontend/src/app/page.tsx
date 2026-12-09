"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useSession } from "@/hooks/use-session";

export default function HomePage() {
  const { user, isLoading } = useSession();
  const router = useRouter();
  useEffect(() => { if (!isLoading) router.replace(user ? "/dashboard" : "/login"); }, [isLoading, user, router]);
  return <div className="grid min-h-screen place-items-center text-sm muted">Ouverture de GymPilote…</div>;
}
