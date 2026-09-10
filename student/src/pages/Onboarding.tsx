import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, DEPARTMENTS, type OnboardingBody } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Input, Label, Select, Textarea } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function Onboarding() {
  const { t } = useTranslation();
  const { refresh } = useAuth();
  const [f, setF] = useState<OnboardingBody>({
    student_id_number: "",
    first_name: "",
    last_name: "",
    department: DEPARTMENTS[0],
    current_gpa: 3.0,
    graduation_year: new Date().getFullYear() + 1,
    phone_number: "",
    bio: "",
  });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof OnboardingBody>(k: K, v: OnboardingBody[K]) =>
    setF((p) => ({ ...p, [k]: v }));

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
    <div className="mx-auto max-w-lg px-4 py-6">
      <Card>
        <CardHeader>
          <CardTitle>{t("onboarding.title")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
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
            <Label>{t("onboarding.department")}</Label>
            <Select value={f.department} onChange={(e) => set("department", e.target.value)}>
              {DEPARTMENTS.map((d) => (
                <option key={d} value={d}>
                  {d}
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
          <Button className="w-full" onClick={submit} disabled={busy}>
            {t("onboarding.save")}
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
