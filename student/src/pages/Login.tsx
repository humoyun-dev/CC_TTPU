import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, type OnboardingBody } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { LangSwitcher } from "@/components/LangSwitcher";
import { ProfileForm, emptyProfile } from "@/components/ProfileForm";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { LoadError } from "@/components/ui/alert";
import { autoLogin, miniAppInitData } from "@/lib/telegram";

/**
 * `register` — profil formasi (POCHTA SO'RALMAYDI, 0017).
 * `waitBot` — "botda tasdiqlang": ro'yxatdan o'tish ham, Telegram orqali
 *   kirish ham shu ekranga tushadi, chunki ikkalasi ham bir xil kutish:
 *   havolani ochib, botda tugmani bosish.
 */
type Mode =
  | "login"
  | "register"
  | "waitBot"
  | "verifying"
  | "telegram"
  | "reset"
  | "resetSent"
  | "setPassword";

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
    // Mini App: forma bir lahza ham ko'rinmasin — kirish natijasini kutamiz.
    if (miniAppInitData() && !autoLogin.disabled()) return "telegram";
    return "login";
  });
  const [pwToken, setPwToken] = useState<string | null>(() => setPasswordTokenFromHash());
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [profile, setProfile] = useState<OnboardingBody>(emptyProfile);
  // Botda tasdiqlash: `kind` qaysi oqim ekanini aytadi, `link` — deep-link.
  const [wait, setWait] = useState<{ kind: "register" | "login"; token: string; link: string } | null>(
    null,
  );

  // Yo'nalishlar ro'yxati ANONIM olinadi: forma autentifikatsiyadan OLDIN
  // to'ldiriladi (0017), ya'ni bu so'rov token bilan ketmaydi.
  const {
    data: programs,
    loading: programsLoading,
    error: programsError,
    reload: reloadPrograms,
  } = useApi(() => api.registerPrograms(), []);
  useEffect(() => {
    if (programs?.length && !profile.program_id) {
      setProfile((p) => ({ ...p, program_id: programs[0].id }));
    }
  }, [programs]);

  // Telegram Mini App — initData bo'lsa parolsiz kirish.
  //
  // Xato ILGARI jim yutilardi (`.catch(() => {})`): talaba sababsiz login
  // formasida qolardi va masalan "Telegram profilga bog'lanmagan" (404) degan,
  // nima qilishni aytadigan server xabarini hech qachon ko'rmasdi. Endi xabar
  // forma ostida chiqadi. StrictMode effektni ikki marta ishga tushiradi —
  // ref bilan bir martaga qulflanadi.
  const tgStarted = useRef(false);
  useEffect(() => {
    if (mode !== "telegram" || tgStarted.current) return;
    tgStarted.current = true;
    api
      .telegramLogin(miniAppInitData())
      .then((r) => setToken(r.access_token))
      .catch((e) => {
        setMode("login");
        setMsg(e instanceof ApiError ? e.message : t("login.telegramFailed"));
      });
  }, [mode, setToken, t]);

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
    const r = await api.registerWeb(profile, i18n.language.toUpperCase());
    setWait({ kind: "register", token: r.token, link: r.deep_link });
    setMode("waitBot");
  });

  const doTelegramSignIn = run(async () => {
    // Mini App ichida imzolangan initData allaqachon bor: botga o'tib tasdiqlash
    // shart emas (chiqib ketgandan keyin qayta kirish shu tugma orqali).
    if (miniAppInitData()) {
      setMsg("");
      tgStarted.current = false;
      setMode("telegram");
      return;
    }
    const r = await api.telegramSignInStart();
    setWait({ kind: "login", token: r.token, link: r.deep_link });
    setMode("waitBot");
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

  /*
   * Botdagi tasdiqni kutish. Har 2 soniyada so'raladi — odam botga o'tib
   * tugmani bosguncha shuncha vaqt ketadi, tezroq so'rash serverni bekorga
   * band qilardi. `expired` holatida to'xtaymiz: havola muddati o'tgan va
   * cheksiz so'rash hech narsa o'zgartirmaydi.
   */
  useEffect(() => {
    if (!wait) return;
    let live = true;
    const tick = async () => {
      try {
        if (wait.kind === "register") {
          const r = await api.registerStatus(wait.token);
          if (!live || r.status === "pending") return;
          if (r.status === "ready" && r.password_token) {
            setPwToken(r.password_token);
            setWait(null);
            setMode("setPassword");
          } else {
            setWait(null);
            setMode("register");
            setMsg(t("login.linkExpired"));
          }
        } else {
          const r = await api.telegramSignInStatus(wait.token);
          if (!live || r.status === "pending") return;
          if (r.access_token) {
            setWait(null);
            await setToken(r.access_token);
          } else {
            setWait(null);
            setMode("login");
            setMsg(t("login.linkExpired"));
          }
        }
      } catch {
        /* tarmoq uzilishi — keyingi tikda qayta urinamiz */
      }
    };
    const id = window.setInterval(tick, 2000);
    return () => {
      live = false;
      window.clearInterval(id);
    };
  }, [wait, setToken, t]);

  const canSubmit = identifier.trim().length > 0 && password.length > 0;
  const canRegister =
    profile.student_id_number.trim().length > 0 &&
    profile.first_name.trim().length > 0 &&
    profile.last_name.trim().length > 0 &&
    !!profile.birth_date &&
    profile.program_id.length > 0;

  return (
    /*
     * Kirish ekrani — muassasa ustuni va ish yuzasi.
     *
     * Ilgari bu markazlashtirilgan karta + orqa fonda xiralashgan dog' edi:
     * har qanday ilovaning kirish ekrani shunday ko'rinadi va universitet
     * tizimi ekani bilinmasdi. Endi chap ustun muassasani AYTADI — muhr,
     * to'liq nom, tizim nomi — o'ng tomon esa faqat ish qiladi.
     */
    <div className="grid min-h-dvh lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
      {/* Muhr — bu dunyoning eng xarakterli buyumi, shuning uchun u
          ekranning birinchi elementi. To'q fonda u oq bosiladi (filtr):
          universitetlar o'z belgisini to'q blankada aynan shunday chop
          etadi. Xiralashgan gradient dog' o'rniga haqiqiy buyum. */}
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
            {mode === "register" || (mode === "waitBot" && wait?.kind === "register")
              ? t("login.registerTitle")
              : mode === "setPassword"
                ? t("login.setPasswordTitle")
                : mode === "reset" || mode === "resetSent"
                  ? t("login.resetTitle")
                  : t("login.title")}
          </h1>

          <div className="pt-5">
          {mode === "verifying" && (
            <p className="py-4 text-center text-sm text-muted-foreground">{t("login.verifying")}</p>
          )}

          {mode === "telegram" && (
            <p role="status" className="py-4 text-center text-sm text-muted-foreground">
              {t("login.telegramSigningIn")}
            </p>
          )}

          {mode === "waitBot" && wait && (
            <div className="space-y-4 text-center">
              {/* Havola YANGI oynada ochiladi: shu sahifa TIRIK qolishi kerak,
                  chunki tasdiqni aynan u kutib turibdi. */}
              <p className="text-sm text-foreground">
                {wait.kind === "register" ? t("login.waitRegister") : t("login.waitLogin")}
              </p>
              <Button asChild className="w-full" size="lg">
                <a href={wait.link} target="_blank" rel="noreferrer">
                  {t("login.openBot")}
                </a>
              </Button>
              <p className="flex items-center justify-center gap-2 text-xs text-muted-foreground">
                <span className="size-1.5 animate-pulse rounded-full bg-signal" />
                {t("login.waitingConfirm")}
              </p>
              <button
                type="button"
                onClick={() => {
                  setWait(null);
                  setMode(wait.kind === "register" ? "register" : "login");
                  setMsg("");
                }}
                className="w-full text-center text-xs text-muted-foreground hover:text-foreground"
              >
                ← {t("login.cancel")}
              </button>
            </div>
          )}

          {mode === "register" && (
            <div className="space-y-3">
              <p className="text-sm text-muted-foreground">{t("login.registerHint")}</p>
              {/* Yo'nalishlar kelmasa ro'yxat o'chiq qoladi — sababi va qayta urinish shu yerda. */}
              {programsError && <LoadError error={programsError} onRetry={reloadPrograms} />}
              <ProfileForm
                value={profile}
                onChange={(k, v) => setProfile((prev) => ({ ...prev, [k]: v }))}
                programs={programs}
                programsLoading={programsLoading}
              />
              <Button
                className="w-full"
                size="lg"
                onClick={doRegister}
                disabled={busy || !canRegister}
              >
                {t("login.register")}
              </Button>
              <button
                type="button"
                onClick={() => {
                  setMode("login");
                  setMsg("");
                }}
                className="w-full text-center text-xs text-muted-foreground hover:text-foreground"
              >
                {t("login.haveAccount")}
              </button>
            </div>
          )}

          {mode === "setPassword" && (
            <div className="space-y-4">
              <p className="text-sm text-muted-foreground">{t("login.setPasswordHint")}</p>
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
              <p className="text-sm text-muted-foreground">{t("login.resetHint")}</p>
              <div>
                {/* Kirish formasidagi AYNAN SHU maydon (`identifier`) —
                    yorlig'i ham bitta kalitdan keladi. */}
                <Label>{t("login.identifier")}</Label>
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
                className="w-full text-center text-xs text-muted-foreground hover:text-foreground"
              >
                ← {t("login.signIn")}
              </button>
            </div>
          )}

          {mode === "resetSent" && (
            <div className="space-y-4 text-center">
              {/* Javob band va bo'sh pochta uchun BIR XIL — mavjudlik oshkor
                  bo'lmaydi. Shuning uchun matn ham shartli emas. */}
              <p className="text-sm text-foreground">{t("login.resetSent")}</p>
              <button
                type="button"
                onClick={() => {
                  setMode("login");
                  setMsg("");
                }}
                className="w-full text-center text-xs text-muted-foreground hover:text-foreground"
              >
                ← {t("login.signIn")}
              </button>
            </div>
          )}

          {mode === "login" && (
            <div className="space-y-4">
              <div>
                <Label>{t("login.identifier")}</Label>
                <Input
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="U14088"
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
                  onKeyDown={(e) => e.key === "Enter" && canSubmit && doLogin()}
                  autoComplete="current-password"
                />
              </div>

              <Button className="w-full" size="lg" onClick={doLogin} disabled={busy || !canSubmit}>
                {t("login.signIn")}
              </Button>

              {/* Telegram orqali kirish — parolsiz yo'l. Botdan ro'yxatdan
                  o'tgan talabada parol umuman bo'lmasligi mumkin (qaror D),
                  ya'ni ko'pchilik uchun bu ASOSIY yo'l. */}
              <div className="flex items-center gap-3 pt-1">
                <span className="h-px flex-1 bg-border" />
                <span className="text-[11px] uppercase tracking-wide text-muted-foreground">
                  {t("login.or")}
                </span>
                <span className="h-px flex-1 bg-border" />
              </div>
              <Button
                variant="outline"
                className="w-full"
                size="lg"
                onClick={doTelegramSignIn}
                disabled={busy}
              >
                {t("login.viaTelegram")}
              </Button>

              <button
                type="button"
                onClick={() => {
                  setMode("register");
                  setMsg("");
                }}
                className="w-full text-center text-xs text-muted-foreground hover:text-foreground"
              >
                {t("login.noAccount")}
              </button>

              <button
                type="button"
                onClick={() => {
                  setMode("reset");
                  setMsg("");
                }}
                className="w-full text-center text-xs text-muted-foreground hover:text-foreground"
              >
                {t("login.forgot")}
              </button>
            </div>
          )}

            {msg && <p className="mt-3 text-xs text-signal">{msg}</p>}
          </div>
        </div>
      </main>
    </div>
  );
}
