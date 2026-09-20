import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { LangSwitcher } from "@/components/LangSwitcher";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";

type Mode = "login" | "register" | "sent" | "verifying" | "reset" | "resetSent" | "setPassword";

// Tasdiqlash havolasi: <origin>/#/verify-email?token=...
// Shell `me` bo'lmaganda Routes'ni umuman ko'rsatmaydi, shuning uchun hash'ni
// shu komponentning o'zi o'qiydi (alohida marshrut qo'shishdan lazyroq).
function tokenFromHash(): string | null {
  const m = window.location.hash.match(/^#\/verify-email\?token=([^&]+)/);
  return m ? decodeURIComponent(m[1]) : null;
}

// Parol o'rnatish havolasi: <origin>/#/set-password?token=...
// Bot [Ha] tugmasi bosilgandan keyin SHU havolani qaytaradi (qaror E).
function setPasswordTokenFromHash(): string | null {
  const m = window.location.hash.match(/^#\/set-password\?token=([^&]+)/);
  return m ? decodeURIComponent(m[1]) : null;
}

export function Login() {
  const { t, i18n } = useTranslation();
  const { setToken } = useAuth();
  const [mode, setMode] = useState<Mode>(() => {
    if (tokenFromHash()) return "verifying";
    if (setPasswordTokenFromHash()) return "setPassword";
    return "login";
  });
  const [pwToken] = useState<string | null>(() => setPasswordTokenFromHash());
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  // Telegram Mini App — initData bo'lsa parolsiz kirish
  useEffect(() => {
    const tg = (window as { Telegram?: { WebApp?: { initData?: string } } }).Telegram?.WebApp;
    if (tg?.initData) {
      void api
        .telegramLogin(tg.initData)
        .then((r) => setToken(r.access_token))
        .catch(() => {});
    }
  }, [setToken]);

  // Pochtadagi tasdiqlash havolasi.
  // StrictMode dev'da effektni IKKI marta ishga tushiradi; token esa bir martalik —
  // ikkinchi chaqiruv 400 qaytarib, MUVAFFAQIYATLI tasdiqni "havola yaroqsiz" deb
  // ko'rsatardi. Ref bilan bir martaga qulflaymiz.
  const verifyStarted = useRef(false);
  useEffect(() => {
    const token = tokenFromHash();
    if (!token || verifyStarted.current) return;
    verifyStarted.current = true;
    void api
      .verifyEmail(token)
      .then(async (r) => {
        window.location.hash = "#/";
        await setToken(r.access_token);
      })
      .catch((e) => {
        window.location.hash = "#/";
        setMode("login");
        setMsg(e instanceof ApiError ? e.message : t("common.error"));
      });
  }, [setToken, t]);

  const run = (fn: () => Promise<void>) => async () => {
    setBusy(true);
    setMsg("");
    try {
      await fn();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  const doLogin = run(async () => {
    const r = await api.login(identifier.trim(), password);
    await setToken(r.access_token);
  });

  const doRegister = run(async () => {
    await api.register(identifier.trim(), password, i18n.language.toUpperCase());
    setMode("sent");
  });

  const doResend = run(async () => {
    await api.resendVerification(identifier.trim(), i18n.language.toUpperCase());
    setMsg(t("login.emailSent"));
  });

  const doResetRequest = run(async () => {
    await api.requestPasswordReset(identifier.trim(), i18n.language.toUpperCase());
    setMode("resetSent");
  });

  const doSetPassword = run(async () => {
    if (!pwToken) return;
    const r = await api.setPassword(pwToken, password);
    window.location.hash = "#/";
    await setToken(r.access_token);
  });

  const canSubmit = identifier.trim().length > 0 && password.length > 0;

  return (
    <div className="relative grid min-h-dvh place-items-center overflow-hidden px-4">
      <div className="absolute inset-x-0 top-0 h-1 bg-accent-500" />
      <div className="pointer-events-none absolute -top-40 left-1/2 h-[32rem] w-[32rem] -translate-x-1/2 rounded-full bg-brand-200/40 blur-3xl" />
      <div className="absolute right-4 top-4">
        <LangSwitcher />
      </div>

      <div className="relative w-full max-w-sm">
        <div className="mb-6 flex flex-col items-center gap-3 text-center">
          <span className="grid h-16 w-16 place-items-center rounded-full bg-white p-2 shadow-[var(--shadow-pop)] ring-1 ring-black/5">
            <img src="/logo.png" alt="TTPU" className="h-full w-full object-contain" />
          </span>
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-ink">
              {mode === "register"
                ? t("login.registerTitle")
                : mode === "setPassword"
                  ? t("login.setPasswordTitle")
                  : mode === "reset" || mode === "resetSent"
                    ? t("login.resetTitle")
                    : t("login.title")}
            </h1>
            <p className="mt-1 text-sm text-muted">TTPU · Talabalar bandligi platformasi</p>
          </div>
        </div>

        <div className="rounded-xl border border-line bg-surface p-6 shadow-[var(--shadow-card)]">
          {mode === "verifying" && (
            <p className="py-4 text-center text-sm text-muted">{t("login.verifying")}</p>
          )}

          {mode === "sent" && (
            <div className="space-y-4 text-center">
              <p className="text-sm text-ink">{t("login.emailSent")}</p>
              <p className="text-xs text-muted">{identifier}</p>
              <Button variant="outline" className="w-full" onClick={doResend} disabled={busy}>
                {t("login.resend")}
              </Button>
              <button
                type="button"
                onClick={() => {
                  setMode("login");
                  setMsg("");
                }}
                className="w-full text-center text-xs text-muted hover:text-ink"
              >
                ← {t("login.signIn")}
              </button>
            </div>
          )}

          {mode === "setPassword" && (
            <div className="space-y-4">
              <p className="text-sm text-muted">{t("login.setPasswordHint")}</p>
              <div>
                <Label>{t("login.newPassword")}</Label>
                <Input
                  type="password"
                  value={password}
                  autoComplete="new-password"
                  onChange={(e) => setPassword(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && password.length > 0 && doSetPassword()}
                />
              </div>
              <Button
                className="w-full"
                onClick={doSetPassword}
                disabled={busy || password.length === 0}
              >
                {t("login.setPasswordAction")}
              </Button>
            </div>
          )}

          {mode === "reset" && (
            <div className="space-y-4">
              {/* Bot orqali ro'yxatdan o'tgan talabada parol UMUMAN yo'q, ya'ni
                  bu forma "tiklash" ham, "birinchi marta o'rnatish" ham. */}
              <p className="text-sm text-muted">{t("login.resetHint")}</p>
              <div>
                <Label>{t("login.email")}</Label>
                <Input
                  value={identifier}
                  autoComplete="username"
                  onChange={(e) => setIdentifier(e.target.value)}
                  onKeyDown={(e) =>
                    e.key === "Enter" && identifier.trim().length > 0 && doResetRequest()
                  }
                />
              </div>
              <Button
                className="w-full"
                onClick={doResetRequest}
                disabled={busy || identifier.trim().length === 0}
              >
                {t("login.resetAction")}
              </Button>
              <button
                type="button"
                onClick={() => {
                  setMode("login");
                  setMsg("");
                }}
                className="w-full text-center text-xs text-muted hover:text-ink"
              >
                ← {t("login.signIn")}
              </button>
            </div>
          )}

          {mode === "resetSent" && (
            <div className="space-y-4 text-center">
              {/* Javob band va bo'sh pochta uchun BIR XIL — mavjudlik oshkor
                  bo'lmaydi. Shuning uchun matn ham shartli emas. */}
              <p className="text-sm text-ink">{t("login.resetSent")}</p>
              <button
                type="button"
                onClick={() => {
                  setMode("login");
                  setMsg("");
                }}
                className="w-full text-center text-xs text-muted hover:text-ink"
              >
                ← {t("login.signIn")}
              </button>
            </div>
          )}

          {(mode === "login" || mode === "register") && (
            <div className="space-y-4">
              <div>
                <Label>{t("login.identifier")}</Label>
                <Input
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="ism.familiya@turin.uz"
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
                  onKeyDown={(e) =>
                    e.key === "Enter" &&
                    canSubmit &&
                    (mode === "login" ? doLogin() : doRegister())
                  }
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                />
                {mode === "register" && (
                  <p className="mt-1 text-[11px] text-muted">{t("login.passwordHint")}</p>
                )}
              </div>

              <Button
                className="w-full"
                size="lg"
                onClick={mode === "login" ? doLogin : doRegister}
                disabled={busy || !canSubmit}
              >
                {mode === "login" ? t("login.signIn") : t("login.register")}
              </Button>

              <button
                type="button"
                onClick={() => {
                  setMode(mode === "login" ? "register" : "login");
                  setMsg("");
                }}
                className="w-full text-center text-xs text-muted hover:text-ink"
              >
                {mode === "login" ? t("login.noAccount") : t("login.haveAccount")}
              </button>

              {mode === "login" && (
                <button
                  type="button"
                  onClick={() => {
                    setMode("reset");
                    setMsg("");
                  }}
                  className="w-full text-center text-xs text-muted hover:text-ink"
                >
                  {t("login.forgot")}
                </button>
              )}
            </div>
          )}

          {msg && <p className="mt-3 text-center text-xs text-muted">{msg}</p>}
        </div>
      </div>
    </div>
  );
}
