import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, errorText } from "@/lib/api";
import { apiMfa, type MfaStage } from "@/lib/apiMfa";
import { useAuth } from "@/lib/auth";
import { LangSwitcher } from "@/components/LangSwitcher";
import { CodeError, CodeField, MfaSetup } from "@/components/mfa/MfaSetup";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";

/*
 * Xodim kirishi ikki bosqichli (0025): parol -> autentifikator kodi.
 * Parol to'g'ri bo'lsa server token o'rniga `mfa` chaqirig'ini qaytaradi:
 *   "verify" — 2FA yoqilgan, kod so'raladi;
 *   "setup"  — hali yoqilmagan va siyosat talab qiladi, shu yerda sozlanadi.
 * Token faqat kod tasdiqlangach beriladi va SHUNDA `setToken` chaqiriladi —
 * oraliq bosqichlar sessiya emas.
 */
export function Login() {
  const { t } = useTranslation();
  const { setToken } = useAuth();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [stage, setStage] = useState<MfaStage | null>(null);
  const [mfaToken, setMfaToken] = useState("");
  const [code, setCode] = useState("");
  const codeRef = useRef<HTMLInputElement>(null);
  const [recovery, setRecovery] = useState(false);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const signIn = async () => {
    setBusy(true);
    setMsg("");
    try {
      const r = await api.login(identifier.trim(), password);
      if (r.access_token) {
        await setToken(r.access_token);
      } else if (r.mfa && r.mfa_token) {
        setMfaToken(r.mfa_token);
        setStage(r.mfa);
      }
    } catch (e) {
      setMsg(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  /** Chaqiriq o'ldi (muddati o'tdi yoki urinishlar tugadi) — parolni qaytadan. */
  const restart = (message = "") => {
    setStage(null);
    setMfaToken("");
    setCode("");
    setRecovery(false);
    setPassword("");
    setMsg(message);
  };

  const verify = async (value = code) => {
    if (busy) return;
    if (recovery ? !value.trim() : value.length !== 6) {
      setMsg(recovery ? t("mfa.needRecovery") : t("mfa.needSix"));
      codeRef.current?.focus();
      return;
    }
    setBusy(true);
    setMsg("");
    try {
      const r = await apiMfa.verify(mfaToken, value);
      await setToken(r.access_token);
    } catch (e) {
      setCode("");
      if (e instanceof ApiError && (e.status === 401 || e.status === 429)) restart(e.message);
      else {
        setMsg(errorText(e));
        codeRef.current?.focus();
      }
    } finally {
      setBusy(false);
    }
  };

  const canSubmit = identifier.trim().length > 0 && password.length > 0;
  const title =
    stage === "verify" ? t("mfa.verifyTitle") : stage === "setup" ? t("mfa.setupTitle") : t("login.title");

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
            {title}
          </h1>

          {stage === null && (
            <div className="space-y-4 pt-5">
              <div>
                <Label htmlFor="login-identifier">{t("login.identifier")}</Label>
                <Input
                  id="login-identifier"
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="admin"
                  autoComplete="username"
                  autoFocus
                />
              </div>
              <div>
                <Label htmlFor="login-password">{t("login.password")}</Label>
                <Input
                  id="login-password"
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
              {msg && <p role="alert" className="text-xs text-destructive">{msg}</p>}
            </div>
          )}

          {stage === "verify" && (
            <div className="space-y-4 pt-5">
              <p className="text-[13px] text-muted-foreground">
                {recovery ? t("mfa.recoveryHint") : t("mfa.verifyHint")}
              </p>
              {recovery ? (
                <div>
                  <Label htmlFor="login-recovery">{t("mfa.recoveryLabel")}</Label>
                  <Input
                    id="login-recovery"
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && verify()}
                    placeholder="abcd-efgh-jkmn"
                    autoComplete="off"
                    autoCapitalize="none"
                    spellCheck={false}
                    maxLength={20}
                    autoFocus
                    className="tracking-wider"
                  />
                </div>
              ) : (
                <CodeField
                  label={t("mfa.codeLabel")}
                  value={code}
                  onChange={(v) => {
                    setCode(v);
                    if (v) setMsg("");
                  }}
                  onComplete={verify}
                  autoFocus
                  invalid={Boolean(msg)}
                  inputRef={codeRef}
                />
              )}
              {msg && <CodeError message={msg} />}
              <Button className="w-full" size="lg" onClick={() => verify()} disabled={busy}>
                {busy ? t("mfa.checking") : t("mfa.confirm")}
              </Button>
              <div className="flex flex-col items-start gap-1 border-t pt-3">
                <Button
                  variant="link"
                  size="sm"
                  className="h-auto px-0"
                  onClick={() => {
                    setRecovery(!recovery);
                    setCode("");
                    setMsg("");
                  }}
                >
                  {recovery ? t("mfa.useApp") : t("mfa.useRecovery")}
                </Button>
                <Button variant="link" size="sm" className="h-auto px-0" onClick={() => restart()}>
                  {t("mfa.back")}
                </Button>
              </div>
            </div>
          )}

          {stage === "setup" && (
            <div className="space-y-4 pt-5">
              <p className="text-[13px] text-foreground">{t("mfa.setupRequired")}</p>
              <MfaSetup
                mfaToken={mfaToken}
                onFatal={restart}
                onDone={(tok) => (tok ? void setToken(tok) : restart())}
                onCancel={() => restart()}
                cancelLabel={t("mfa.back")}
              />
            </div>
          )}
        </div>
      </main>
    </div>
  );
}
