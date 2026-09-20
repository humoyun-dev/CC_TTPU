import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  api,
  ApiError,
  EMPLOYMENT_STATUSES,
  type OnboardingBody,
} from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Input, Label, Select, Textarea } from "@/components/ui/input";
import { Card, CardContent } from "@/components/ui/card";

export function Onboarding() {
  const { t } = useTranslation();
  const { refresh } = useAuth();
  const [f, setF] = useState<OnboardingBody>({
    student_id_number: "",
    first_name: "",
    last_name: "",
    program_id: "",
    current_gpa: 3.0,
    graduation_year: new Date().getFullYear() + 1,
    phone_number: "",
    bio: "",
    // Standart "ish izlayapti": platformaning maqsadi shu va talaba
    // boshqasini tanlashi mumkin. BOSH QOLDIRILMAYDI — backend majburiy
    // deb talab qiladi va bo'sh qiymat 422 berardi.
    employment_status: "SEEKING",
    employment_company: "",
    employment_position: "",
    seeking_goal: "",
  });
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
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-white p-1 shadow-sm ring-1 ring-black/5">
          <img src="/logo-mark.png" alt="TTPU" className="h-full w-full object-contain" />
        </span>
        <div>
          <h1 className="text-lg font-semibold tracking-tight text-ink">
            {t("onboarding.title")}
          </h1>
          <p className="text-sm text-muted">TTPU · Talabalar bandligi</p>
        </div>
      </div>
      <Card>
        <CardContent className="space-y-3 pt-5">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <Label>{t("onboarding.firstName")}</Label>
              <Input value={f.first_name} onChange={(e) => set("first_name", e.target.value)} />
            </div>
            <div>
              <Label>{t("onboarding.lastName")}</Label>
              <Input value={f.last_name} onChange={(e) => set("last_name", e.target.value)} />
            </div>
          </div>
          <div>
            <Label>{t("onboarding.studentId")}</Label>
            <Input
              value={f.student_id_number}
              onChange={(e) => set("student_id_number", e.target.value)}
            />
          </div>
          <div>
            <Label>{t("onboarding.program")}</Label>
            <Select
              value={f.program_id}
              disabled={programsLoading || !programs?.length}
              onChange={(e) => set("program_id", e.target.value)}
            >
              {!programs?.length && <option value="">{t("onboarding.programEmpty")}</option>}
              {programs?.map((pr) => (
                <option key={pr.id} value={pr.id}>
                  {pr.label}
                </option>
              ))}
            </Select>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <Label>{t("onboarding.gpa")}</Label>
              <Input
                type="number"
                step="0.01"
                value={f.current_gpa}
                onChange={(e) => set("current_gpa", Number(e.target.value))}
              />
            </div>
            <div>
              <Label>{t("onboarding.gradYear")}</Label>
              <Input
                type="number"
                value={f.graduation_year}
                onChange={(e) => set("graduation_year", Number(e.target.value))}
              />
            </div>
          </div>
          <div>
            <Label>{t("onboarding.employmentStatus")}</Label>
            <Select
              value={f.employment_status}
              onChange={(e) => set("employment_status", e.target.value)}
            >
              {EMPLOYMENT_STATUSES.map((s) => (
                <option key={s} value={s}>
                  {t(`employment.${s}`)}
                </option>
              ))}
            </Select>
          </div>
          {/* Bandlik holati SO'ROVNOMA javobi (qaror K): u muayyan sanadagi
              holatni bildiradi va hisobotlarda shu asosda sanaladi. Shuning
              uchun "ishlayapti" deganда QAYERDA ekani ham so'raladi — aks
              holda hisobotda "band" deb turadi, lekin tasdiqlanmagan. */}
          {(f.employment_status === "EMPLOYED" ||
            f.employment_status === "SELF_EMPLOYED") && (
            <div className="grid grid-cols-2 gap-3">
              <div>
                <Label>{t("onboarding.employmentCompany")}</Label>
                <Input
                  value={f.employment_company ?? ""}
                  onChange={(e) => set("employment_company", e.target.value)}
                />
              </div>
              <div>
                <Label>{t("onboarding.employmentPosition")}</Label>
                <Input
                  value={f.employment_position ?? ""}
                  onChange={(e) => set("employment_position", e.target.value)}
                />
              </div>
            </div>
          )}
          {f.employment_status === "SEEKING" && (
            <div>
              <Label>{t("onboarding.seekingGoal")}</Label>
              <Input
                value={f.seeking_goal ?? ""}
                onChange={(e) => set("seeking_goal", e.target.value)}
              />
            </div>
          )}
          <div>
            <Label>{t("onboarding.phone")}</Label>
            <Input
              value={f.phone_number ?? ""}
              onChange={(e) => set("phone_number", e.target.value)}
            />
          </div>
          <div>
            <Label>{t("onboarding.bio")}</Label>
            <Textarea value={f.bio ?? ""} onChange={(e) => set("bio", e.target.value)} />
          </div>
          {err && <p className="text-xs text-red-600">{err}</p>}
          <Button className="w-full" onClick={submit} disabled={busy || !f.program_id}>
            {t("onboarding.save")}
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
