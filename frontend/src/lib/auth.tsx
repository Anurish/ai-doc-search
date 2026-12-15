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
import { api, ApiError } from "@/lib/api";

export type User = {
  id: string;
  email: string;
  display_name: string;
  is_active: boolean;
  created_at: string;
  email_verified_at?: string | null;
  has_password?: boolean;
  google_linked?: boolean;
};

export type AuthOptions = { email_verification: boolean; google: boolean; session_minutes: number };

export async function withSessionWrite<T>(action: () => Promise<T>): Promise<T> {
  return navigator.locks ? await navigator.locks.request("documind-session", action) : action();
}

type AuthContextValue = {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, displayName: string, password: string) => Promise<User | null>;
  logout: () => Promise<void>;
  setCurrentUser: (user: User | null) => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const authVersion = useRef(0);
  const userId = user?.id;

  const setCurrentUser = useCallback((currentUser: User | null) => {
    authVersion.current += 1;
    setUser(currentUser);
  }, []);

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

  useEffect(() => {
    if (!userId) return;
    let active = true;
    let timer: number | undefined;
    let lastActivity = Date.now();
    const markActive = () => { lastActivity = Date.now(); };
    window.addEventListener("pointerdown", markActive);
    window.addEventListener("keydown", markActive);
    api.get<AuthOptions>("/auth/options").then(({ session_minutes }) => {
      if (!active || !session_minutes) return;
      const halfLifetime = session_minutes * 30_000;
      timer = window.setInterval(() => {
        const version = authVersion.current;
        void withSessionWrite(async () => {
          if (!active || version !== authVersion.current || document.hidden) return;
          try {
            if (Date.now() - lastActivity < halfLifetime) {
              await api.post("/auth/session/refresh");
            } else {
              await api.get("/auth/me");
            }
          } catch (error) {
            if (active && version === authVersion.current && error instanceof ApiError && error.status === 401) {
              setCurrentUser(null);
            }
          }
        });
      }, halfLifetime);
    }).catch(() => {});
    return () => {
      active = false;
      window.clearInterval(timer);
      window.removeEventListener("pointerdown", markActive);
      window.removeEventListener("keydown", markActive);
    };
  }, [userId, setCurrentUser]);

  const login = useCallback(async (email: string, password: string) => {
    await withSessionWrite(async () => {
      setCurrentUser(await api.post<User>("/auth/session", { email, password }));
    });
  }, [setCurrentUser]);

  const register = useCallback(
    async (email: string, displayName: string, password: string) => {
      return api.post<User | null>("/auth/register", {
        email,
        display_name: displayName,
        password,
      });
    },
    [],
  );

  const logout = useCallback(async () => {
    await withSessionWrite(async () => {
      await api.post("/auth/logout");
      setCurrentUser(null);
    });
  }, [setCurrentUser]);

  const value = useMemo(
    () => ({ user, loading, login, register, logout, setCurrentUser }),
    [user, loading, login, register, logout, setCurrentUser],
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
