import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { authApi, clearStoredTokens, getStoredTokens, setStoredTokens } from "../api/client";
import type { UserMe } from "../types/api";

interface AuthContextValue {
  user: UserMe | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (payload: {
    email: string;
    full_name: string;
    password: string;
    target_role: string;
    experience_level: string;
  }) => Promise<void>;
  logout: () => void;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserMe | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshUser = useCallback(async () => {
    const { access, refresh } = getStoredTokens();
    if (!access && !refresh) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const me = await authApi.getMe();
      setUser(me);
    } catch {
      clearStoredTokens();
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshUser();
  }, [refreshUser]);

  const login = async (email: string, password: string) => {
    const tokens = await authApi.login({ email, password });
    setStoredTokens(tokens);
    await refreshUser();
  };

  const register = async (payload: {
    email: string;
    full_name: string;
    password: string;
    target_role: string;
    experience_level: string;
  }) => {
    const tokens = await authApi.register(payload);
    setStoredTokens(tokens);
    await refreshUser();
  };

  const logout = () => {
    void authApi.logout();
    clearStoredTokens();
    setUser(null);
  };

  return (
    <AuthContext.Provider value={{ user, loading, login, register, logout, refreshUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
