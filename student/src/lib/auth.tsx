import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, token, type Me } from "./api";
import { autoLogin } from "./telegram";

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
    } catch {
      token.clear();
      setMe(null);
    } finally {
      setLoading(false);
    }
  };

  const setToken = async (t: string) => {
    token.set(t);
    autoLogin.enable();
    setLoading(true);
    await refresh();
  };

  const logout = () => {
    token.clear();
    // Ataylab chiqdi — Mini App initData bilan darhol qayta kirib qo'ymasin.
    autoLogin.disable();
    setMe(null);
  };

  useEffect(() => {
    void refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <Ctx.Provider value={{ me, loading, refresh, setToken, logout }}>{children}</Ctx.Provider>
  );
}
