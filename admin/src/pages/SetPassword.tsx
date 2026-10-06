import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router-dom";
import { CheckCircle2 } from "lucide-react";
import { errorText } from "@/lib/api";
import { apiStaff } from "@/lib/apiStaff";
import { LangSwitcher } from "@/components/LangSwitcher";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";

// Backend `PASSWORD_MIN_LENGTH` (8). Server baribir tekshiradi — bu faqat erta ogohlantirish.
const MIN = 8;

/**
 * Xodim parolini o'rnatadi — texnik admin bergan bir martalik havoladan
 * (`#/set-password?token=...`, 72 soat). Kirishsiz ochiladi.
 *
 * O'rnatgach AVTOMATIK KIRMAYDI: xodim kirishi 2FA bilan, uni kirish
 * sahifasi boshqaradi. Javobdagi token ataylab tashlab yuboriladi.
 */
export function SetPassword() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const tokenValue = params.get("token") ?? "";
  const [pw, setPw] = useState("");
  const [again, setAgain] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  const submit = async () => {
    if (pw.length < MIN) return setErr(t("staff.setPassword.tooShort", { n: MIN }));
    if (pw !== again) return setErr(t("staff.setPassword.mismatch"));
    setBusy(true);
    setErr("");
    try {
      await apiStaff.setPassword(tokenValue, pw);
      setDone(true);
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const toLogin = (
    <Button className="w-full" onClick={() => navigate("/", { replace: true })}>
      {t("staff.setPassword.toLogin")}
    </Button>
  );

  return (
    <div className="relative grid min-h-dvh place-items-center bg-brand-900 px-4 py-10">
      <div className="absolute right-4 top-4 w-36 sm:right-8 sm:top-6">
        <LangSwitcher tone="dark" />
      </div>
      <div className="w-full max-w-sm rounded-lg border bg-card p-6 shadow-lg">
        <h1 className="border-b pb-2.5 text-lg font-semibold">{t("staff.setPassword.title")}</h1>
        {done ? (
          <div className="space-y-4 pt-5">
            <Alert variant="success">
              <CheckCircle2 />
              <AlertDescription>{t("staff.setPassword.done")}</AlertDescription>
            </Alert>
            {toLogin}
          </div>
        ) : !tokenValue ? (
          <div className="space-y-4 pt-5">
            <Alert variant="destructive">
              <AlertDescription>{t("staff.setPassword.noToken")}</AlertDescription>
            </Alert>
            {toLogin}
          </div>
        ) : (
          <form
            className="space-y-4 pt-5"
            onSubmit={(e) => {
              e.preventDefault();
              void submit();
            }}
          >
            <p className="text-[13px] text-muted-foreground">{t("staff.setPassword.hint", { n: MIN })}</p>
            <div>
              <Label htmlFor="sp-new">{t("staff.setPassword.new")}</Label>
              <Input
                id="sp-new"
                type="password"
                autoComplete="new-password"
                autoFocus
                value={pw}
                onChange={(e) => setPw(e.target.value)}
              />
            </div>
            <div>
              <Label htmlFor="sp-again">{t("staff.setPassword.again")}</Label>
              <Input
                id="sp-again"
                type="password"
                autoComplete="new-password"
                value={again}
                onChange={(e) => setAgain(e.target.value)}
              />
            </div>
            {err && (
              <Alert variant="destructive">
                <AlertDescription>{err}</AlertDescription>
              </Alert>
            )}
            <Button type="submit" className="w-full" size="lg" disabled={busy || !pw || !again}>
              {t("staff.setPassword.submit")}
            </Button>
          </form>
        )}
      </div>
    </div>
  );
}
