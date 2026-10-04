import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, SESSION_EXPIRED, token, type Me } from "./api";

type AuthCtx = {
  me: Me | null;
  loading: boolean;
  refresh: () => Promise<void>;
  setToken: (t: string) => Promise<void>;
  logout: () => void;
};

const Ctx = createContext<AuthCtx>(null!);
export const useAuth = () => useContext(Ctx);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = async () => {
    if (!token.get()) {
      setMe(null);
      setLoading(false);
      return;
    }
    try {
      setMe(await api.me());
    } catch (e) {
      // Token FAQAT 401 da o'chiriladi. Ilgari har qanday xato (tarmoq
      // uzilishi, 502) tokenni o'chirib, xodimni qayta kirishga majburlardi (A8).
      if (e instanceof ApiError && e.status === 401) token.clear();
      setMe(null);
    } finally {
      setLoading(false);
    }
  };

  const setToken = async (t: string) => {
    token.set(t);
    setLoading(true);
    await refresh();
  };

  const logout = () => {
    token.clear();
    setMe(null);
  };

  useEffect(() => {
    void refresh();
    // Sessiya o'rtasida 401 — `req` tokenni o'chirgan, bu yerda kirish sahifasiga qaytamiz.
    const expired = () => setMe(null);
    window.addEventListener(SESSION_EXPIRED, expired);
    return () => window.removeEventListener(SESSION_EXPIRED, expired);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <Ctx.Provider value={{ me, loading, refresh, setToken, logout }}>{children}</Ctx.Provider>
  );
}
