import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function Login() {
  const { t } = useTranslation();
  const { setToken } = useAuth();
  const [step, setStep] = useState<"id" | "code">("id");
  const [identifier, setIdentifier] = useState("");
  const [code, setCode] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const wrap = (fn: () => Promise<void>) => async () => {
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

  const send = wrap(async () => {
    await api.otpRequest(identifier.trim());
    setStep("code");
  });
  const verify = wrap(async () => {
    const r = await api.otpVerify(identifier.trim(), code.trim());
    await setToken(r.access_token);
  });

  return (
    <div className="mx-auto mt-24 max-w-sm px-4">
      <Card>
        <CardHeader>
          <CardTitle>{t("login.title")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {step === "id" ? (
            <>
              <Label>{t("login.identifier")}</Label>
              <Input value={identifier} onChange={(e) => setIdentifier(e.target.value)} />
              <Button className="w-full" onClick={send} disabled={busy || !identifier}>
                {t("login.sendCode")}
              </Button>
            </>
          ) : (
            <>
              <Label>{t("login.code")}</Label>
              <Input value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" />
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
