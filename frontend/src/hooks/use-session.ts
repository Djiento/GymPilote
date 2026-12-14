"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import type { CurrentUser } from "@/types/auth";

export const SESSION_KEY = ["session", "me"];
export function useSession() {
  const queryClient = useQueryClient();
  const router = useRouter();
  const session = useQuery({ queryKey: SESSION_KEY, queryFn: ({ signal }) => api.me(signal), retry: false });
  const login = useMutation({ mutationFn: ({ email, password }: { email: string; password: string; next?: string }) => api.login(email, password), onSuccess: async (_user, variables) => { const currentUser = await api.me(); queryClient.setQueryData<CurrentUser>(SESSION_KEY, currentUser); const next = variables.next?.startsWith("/") && !variables.next.startsWith("//") ? variables.next : currentUser.roles.length === 1 && currentUser.roles.includes("CLIENT") ? "/portal" : "/dashboard"; router.replace(next); } });
  const logout = useMutation({ mutationFn: api.logout, onSettled: () => { queryClient.clear(); queryClient.setQueryData(SESSION_KEY, null); router.replace("/login"); } });
  const selectEstablishment = useMutation({ mutationFn: api.selectEstablishment, onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: SESSION_KEY }); } });
  return { ...session, user: session.data ?? null, login, logout, selectEstablishment };
}
