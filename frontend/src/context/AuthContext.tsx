import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import {
  ApiError,
  authApi,
  clearStoredToken,
  getStoredToken,
  scheduleApi,
  setStoredToken,
  UNAUTHORIZED_EVENT,
} from "../api/client";
import type { CaregiverOut } from "../types/api";
import { getCairoTodayIso } from "../utils/time";

export type AuthMode = "checking" | "authenticated" | "open" | "required" | "offline";

interface AuthContextValue {
  mode: AuthMode;
  caregiver: CaregiverOut | null;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<AuthMode>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useState<AuthMode>("checking");
  const [caregiver, setCaregiver] = useState<CaregiverOut | null>(null);

  const probeOpenAccess = useCallback(async (): Promise<AuthMode> => {
    try {
      await scheduleApi.forDay(getCairoTodayIso());
      setMode("open");
      return "open";
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setMode("required");
        return "required";
      }
      setMode("offline");
      return "offline";
    }
  }, []);

  const refresh = useCallback(async (): Promise<AuthMode> => {
    setMode("checking");
    const token = getStoredToken();
    if (token) {
      try {
        const me = await authApi.me();
        setCaregiver(me);
        setMode("authenticated");
        return "authenticated";
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          clearStoredToken();
          setCaregiver(null);
          return probeOpenAccess();
        }
        setCaregiver(null);
        setMode("offline");
        return "offline";
      }
    }
    setCaregiver(null);
    return probeOpenAccess();
  }, [probeOpenAccess]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    const handleUnauthorized = () => {
      clearStoredToken();
      setCaregiver(null);
      setMode("required");
    };
    window.addEventListener(UNAUTHORIZED_EVENT, handleUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, handleUnauthorized);
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const tokenRes = await authApi.login({ username, password });
    setStoredToken(tokenRes.access_token);
    const me = await authApi.me();
    setCaregiver(me);
    setMode("authenticated");
  }, []);

  const logout = useCallback(async () => {
    clearStoredToken();
    setCaregiver(null);
    await probeOpenAccess();
  }, [probeOpenAccess]);

  return (
    <AuthContext.Provider value={{ mode, caregiver, login, logout, refresh }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
