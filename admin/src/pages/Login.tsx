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
    /*
     * Xodim kirishi — talaba portali bilan BIR XIL tuzilma, boshqa matn.
     * Ikki ilova bitta muassasaning ikki eshigi; ular bir oilaga o'xshashi
     * kerak, lekin xodim qayerga kirayotganini ham bilishi kerak.
     */
    <div className="grid min-h-dvh lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
      {/* Muhr to'q fonda oq bosiladi — talaba portali bilan bir xil
          kompozitsiya, boshqa matn. */}
      <aside className="flex items-center bg-brand-900 px-6 py-10 text-white lg:px-12">
        <div className="w-full max-w-[26rem]">
          <img
            src="/logo.png"
            alt=""
            aria-hidden="true"
            className="h-16 w-16 object-contain lg:h-28 lg:w-28"
            style={{ filter: "brightness(0) invert(1)" }}
          />
          {/* "TTPU" qisqartmasi olib tashlandi: muhrning o'zida ham, pastdagi
              to'liq nomda ham u bor edi — uchinchi takror ortiqcha. */}
          <p className="mt-5 text-sm leading-snug text-brand-200 lg:text-[15px]">
            {t("login.institution")}
          </p>
          <hr className="my-5 border-0 border-t border-brand-700 lg:my-6" />
          <p className="text-[26px] font-semibold leading-tight lg:text-[34px]">
            {t("login.platform")}
          </p>
        </div>
      </aside>

      <main className="relative flex flex-col items-center justify-center px-4 py-10 sm:px-8">
        <div className="absolute right-4 top-4 sm:right-8 sm:top-6">
          <LangSwitcher />
        </div>

        <div className="w-full max-w-sm">
          <h1 className="border-b border-border pb-2.5 text-lg font-semibold text-foreground">
            {t("login.title")}
          </h1>
          <div className="space-y-4 pt-5">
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
            {msg && <p className="text-xs text-signal">{msg}</p>}
          </div>
        </div>
      </main>
    </div>
  );
}
