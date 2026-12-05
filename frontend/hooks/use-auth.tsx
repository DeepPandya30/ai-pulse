"use client";

import { createContext, useCallback, useContext, type ReactNode } from "react";
import useSWR, { useSWRConfig } from "swr";

import { fetcher } from "@/lib/api";
import { authApi } from "@/services/news";
import type { User } from "@/types";

interface AuthState {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<User>;
  register: (name: string, email: string, password: string) => Promise<User>;
  logout: () => Promise<void>;
  refresh: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

async function sessionFetcher(path: string): Promise<User | null> {
  return (await fetcher<{ user: User | null }>(path)).user;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const { data, isLoading, mutate } = useSWR("/auth/session", sessionFetcher, { revalidateOnFocus: false });
  const { mutate: globalMutate } = useSWRConfig();

  const resetCache = useCallback(() => globalMutate((key) => key !== "/auth/session", undefined, { revalidate: true }), [globalMutate]);

  const login = useCallback(async (email: string, password: string) => {
    const { user } = await authApi.login(email, password);
    await mutate(user, { revalidate: false });
    resetCache();
    return user;
  }, [mutate, resetCache]);

  const register = useCallback(async (name: string, email: string, password: string) => {
    const { user } = await authApi.register(name, email, password);
    await mutate(user, { revalidate: false });
    resetCache();
    return user;
  }, [mutate, resetCache]);

  const logout = useCallback(async () => {
    try {
      await authApi.logout();
    } finally {
      await mutate(null, { revalidate: false });
      resetCache();
    }
  }, [mutate, resetCache]);

  return (
    <AuthContext.Provider value={{ user: data ?? null, loading: isLoading, login, register, logout, refresh: () => mutate() }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
