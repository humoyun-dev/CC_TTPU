import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, type OnboardingBody } from "@/lib/api";
import { ProfileForm, emptyProfile } from "@/components/ProfileForm";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

export function Onboarding() {
  const { t } = useTranslation();
  const { refresh } = useAuth();
  const [f, setF] = useState<OnboardingBody>(emptyProfile);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof OnboardingBody>(k: K, v: OnboardingBody[K]) =>
    setF((p) => ({ ...p, [k]: v }));

  // Yo'nalishlar ro'yxati serverdagi katalogdan — u har yili o'zgarishi mumkin.
  const { data: programs, loading: programsLoading } = useApi(() => api.programs(), []);
  // Ro'yxat kelgach birinchisini tanlaymiz; bo'sh bo'lsa tanlov ham bo'sh qoladi
  // va yuborish tugmasi o'chadi (tasodifan bo'sh `program_id` ketmasin).
  useEffect(() => {
    if (programs?.length && !f.program_id) set("program_id", programs[0].id);
  }, [programs]);

  const submit = async () => {
    setBusy(true);
    setErr("");
    try {
      await api.onboard(f);
      await refresh();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-lg px-4 py-10">
      <div className="mb-5 flex items-center gap-3">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-white p-1 ring-1 ring-black/5">
          <img src="/logo-mark.png" alt="TTPU" className="h-full w-full object-contain" />
        </span>
        <div>
          <h1 className="text-lg font-semibold tracking-tight text-foreground">
            {t("onboarding.title")}
          </h1>
          <p className="text-sm text-muted-foreground">TTPU · Talabalar bandligi</p>
        </div>
      </div>
      <Card>
        <CardContent className="space-y-3 pt-5">
          <ProfileForm
            value={f}
            onChange={set}
            programs={programs}
            programsLoading={programsLoading}
          />
          {err && <p className="text-xs text-destructive">{err}</p>}
          <Button className="w-full" onClick={submit} disabled={busy || !f.program_id}>
            {t("onboarding.save")}
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
