"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { api } from "@/lib/api";

export type User = {
  id: string;
  email: string;
  display_name: string;
  is_active: boolean;
  created_at: string;
};

type AuthContextValue = {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, displayName: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const authVersion = useRef(0);

  useEffect(() => {
    let active = true;
    const version = authVersion.current;
    try {
      window.localStorage.removeItem("documind_token");
    } catch {
      // The current session comes from the cookie even when storage is unavailable.
    }
    api.get<User>("/auth/me")
      .then((currentUser) => {
        if (active && authVersion.current === version) setUser(currentUser);
      })
      .catch(() => {
        if (active && authVersion.current === version) setUser(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const currentUser = await api.post<User>("/auth/session", { email, password });
    authVersion.current += 1;
    setUser(currentUser);
  }, []);

  const register = useCallback(
    async (email: string, displayName: string, password: string) => {
      await api.post("/auth/register", {
        email,
        display_name: displayName,
        password,
      });
    },
    [],
  );

  const logout = useCallback(async () => {
    await api.post("/auth/logout");
    authVersion.current += 1;
    setUser(null);
  }, []);

  const value = useMemo(
    () => ({ user, loading, login, register, logout }),
    [user, loading, login, register, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return context;
}
