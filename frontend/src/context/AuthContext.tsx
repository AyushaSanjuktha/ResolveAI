import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { fetchCurrentUser, login, register } from "@/api/auth";
import { setToken, subscribeToAuthChanges } from "@/api/client";
import type { UserRead, UserRole } from "@/types";

export interface AuthState {
  user: UserRead | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<UserRead>;
  register: (input: {
    email: string;
    full_name: string;
    password: string;
  }) => Promise<UserRead>;
  logout: () => void;
  hasRole: (...roles: UserRole[]) => boolean;
  isStaff: boolean;
}

/** Exposed so tests can supply an auth state without a live API. */
export const AuthContext = createContext<AuthState | null>(null);

const STAFF_ROLES: UserRole[] = ["admin", "manager", "support_agent"];

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserRead | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const loadUser = useCallback(async () => {
    const token = localStorage.getItem("resolveai.access_token");
    if (!token) {
      setUser(null);
      setIsLoading(false);
      return;
    }
    try {
      const current = await fetchCurrentUser();
      setUser(current);
    } catch {
      setToken(null);
      setUser(null);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadUser();
    // A token written by another tab should re-hydrate this one.
    return subscribeToAuthChanges(() => void loadUser());
  }, [loadUser]);

  const handleLogin = useCallback(async (email: string, password: string) => {
    const response = await login(email, password);
    setToken(response.access_token);
    // The full user object ships with the token response; verify against
    // /auth/me only if the caller needs fresh state later.
    setUser(response.user);
    return response.user;
  }, []);

  const handleRegister = useCallback(
    async (input: { email: string; full_name: string; password: string }) => {
      return register(input);
    },
    [],
  );

  const logout = useCallback(() => {
    setToken(null);
    setUser(null);
  }, []);

  const value = useMemo<AuthState>(
    () => ({
      user,
      isAuthenticated: Boolean(user),
      isLoading,
      login: handleLogin,
      register: handleRegister,
      logout,
      hasRole: (...roles: UserRole[]) => Boolean(user && roles.includes(user.role)),
      isStaff: Boolean(user && STAFF_ROLES.includes(user.role)),
    }),
    [user, isLoading, handleLogin, handleRegister, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}