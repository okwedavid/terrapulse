"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, ReactNode } from "react";
import { api } from "./api";

type User = {
  id: string;
  email: string;
  display_name: string | null;
  role: string;
  is_verified: boolean;
};

type AuthState = {
  user: User | null;
  token: string | null;
  ready: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, displayName: string) => Promise<void>;
  logout: () => void;
};

const AuthContext = createContext<AuthState | null>(null);
const TOKEN_KEY = "terrapulse.token";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [ready, setReady] = useState(false);

  // Restore a session on load and confirm it is still valid.
  useEffect(() => {
    let cancelled = false;
    const stored = typeof window !== "undefined" ? window.localStorage.getItem(TOKEN_KEY) : null;
    if (!stored) {
      setReady(true);
      return;
    }
    // /auth/me returns the user object at the top level, not wrapped in {user}. Reading r.user
    // here left `user` undefined after every reload, which silently hid the Moderation nav link
    // and every other role-gated control for a signed-in moderator.
    api
      .get<User | { user: User }>("/auth/me", stored)
      .then((r) => {
        if (cancelled) return;
        const restored = ("user" in r && r.user ? r.user : (r as User));
        setUser(restored);
        setToken(stored);
      })
      .catch(() => {
        window.localStorage.removeItem(TOKEN_KEY);
      })
      .finally(() => !cancelled && setReady(true));
    return () => {
      cancelled = true;
    };
  }, []);

  const persist = useCallback((access: string, u: User) => {
    window.localStorage.setItem(TOKEN_KEY, access);
    setToken(access);
    setUser(u);
  }, []);

  const login = useCallback(
    async (email: string, password: string) => {
      const r = await api.post<{ access_token: string; user: User }>("/auth/login", { email, password });
      persist(r.access_token, r.user);
    },
    [persist],
  );

  const register = useCallback(
    async (email: string, password: string, displayName: string) => {
      const r = await api.post<{ access_token: string; user: User }>("/auth/register", {
        email,
        password,
        display_name: displayName,
      });
      persist(r.access_token, r.user);
    },
    [persist],
  );

  const logout = useCallback(() => {
    window.localStorage.removeItem(TOKEN_KEY);
    setToken(null);
    setUser(null);
  }, []);

  const value = useMemo(
    () => ({ user, token, ready, login, register, logout }),
    [user, token, ready, login, register, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
