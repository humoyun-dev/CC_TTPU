import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { LangSwitcher } from "@/components/LangSwitcher";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";

export function Login() {
  const { t } = useTranslation();
  const { setToken } = useAuth();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const signIn = async () => {
    setBusy(true);
    setMsg("");
    try {
      const r = await api.login(identifier.trim(), password);
      await setToken(r.access_token);
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  const canSubmit = identifier.trim().length > 0 && password.length > 0;

  return (
    <div className="relative grid min-h-dvh place-items-center overflow-hidden bg-brand-900 px-4">
      <div className="absolute inset-x-0 top-0 h-1 bg-accent-500" />
      <div className="pointer-events-none absolute -top-40 left-1/2 h-[32rem] w-[32rem] -translate-x-1/2 rounded-full bg-brand-600/30 blur-3xl" />
      <div className="absolute right-4 top-4">
        <LangSwitcher />
      </div>

      <div className="relative w-full max-w-sm">
        <div className="mb-6 flex flex-col items-center gap-3 text-center">
          <span className="grid h-16 w-16 place-items-center rounded-full bg-white p-2 shadow-[var(--shadow-pop)]">
            <img src="/logo.png" alt="TTPU" className="h-full w-full object-contain" />
          </span>
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-white">
              {t("login.title")}
            </h1>
            <p className="mt-1 text-sm text-brand-200/70">TTPU · Boshqaruv paneli</p>
          </div>
        </div>

        <div className="rounded-xl border border-line bg-surface p-6 shadow-[var(--shadow-pop)]">
          <div className="space-y-4">
            <div>
              <Label>{t("login.identifier")}</Label>
              <Input
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                placeholder="admin"
                autoComplete="username"
                autoFocus
              />
            </div>
            <div>
              <Label>{t("login.password")}</Label>
              <Input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && canSubmit && signIn()}
                autoComplete="current-password"
              />
            </div>
            <Button className="w-full" size="lg" onClick={signIn} disabled={busy || !canSubmit}>
              {t("login.verify")}
            </Button>
            {msg && <p className="text-center text-xs text-muted">{msg}</p>}
          </div>
        </div>
      </div>
    </div>
  );
}
