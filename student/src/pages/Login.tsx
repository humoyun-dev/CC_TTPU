import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function Login() {
  const { t, i18n } = useTranslation();
  const { setToken } = useAuth();
  const [step, setStep] = useState<"id" | "code">("id");
  const [identifier, setIdentifier] = useState("");
  const [code, setCode] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const tg = (window as { Telegram?: { WebApp?: { initData?: string } } }).Telegram?.WebApp;
    if (tg?.initData) {
      void api
        .telegramLogin(tg.initData)
        .then((r) => setToken(r.access_token))
        .catch(() => {});
    }
  }, [setToken]);

  const send = async () => {
    setBusy(true);
    setMsg("");
    try {
      await api.otpRequest(identifier.trim());
      setStep("code");
      setMsg(t("login.codeSent"));
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  const verify = async () => {
    setBusy(true);
    setMsg("");
    try {
      const r = await api.otpVerify(identifier.trim(), code.trim(), i18n.language.toUpperCase());
      await setToken(r.access_token);
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto mt-16 max-w-sm px-4">
      <Card>
        <CardHeader>
          <CardTitle>{t("login.title")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {step === "id" ? (
            <>
              <div>
                <Label>{t("login.identifier")}</Label>
                <Input
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                  placeholder="ism.familiya@turin.uz"
                />
              </div>
              <Button className="w-full" onClick={send} disabled={busy || !identifier}>
                {t("login.sendCode")}
              </Button>
            </>
          ) : (
            <>
              <div>
                <Label>{t("login.code")}</Label>
                <Input
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  inputMode="numeric"
                  placeholder="123456"
                />
              </div>
              <Button className="w-full" onClick={verify} disabled={busy || !code}>
                {t("login.verify")}
              </Button>
            </>
          )}
          {msg && <p className="text-xs text-slate-500">{msg}</p>}
        </CardContent>
      </Card>
    </div>
  );
}
