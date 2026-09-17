import { useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api, ApiError, CEFR, DEPARTMENTS, JOB_STATUSES, type JobBody } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Input, Label, Select, Textarea } from "@/components/ui/input";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const empty: JobBody = {
  company_name: "",
  title: "",
  target_department: DEPARTMENTS[0],
  min_gpa: 3,
  min_language_level: "",
  required_skills: [],
  description: "",
};

export function Jobs() {
  const { t } = useTranslation();
  const { data, loading, reload } = useApi(() => api.jobs(), []);
  const [f, setF] = useState<JobBody & { skillsText: string }>({ ...empty, skillsText: "" });
  const [err, setErr] = useState("");
  const set = (patch: Partial<typeof f>) => setF((p) => ({ ...p, ...patch }));

  const create = async () => {
    setErr("");
    try {
      await api.createJob({
        ...f,
        min_language_level: f.min_language_level || null,
        required_skills: f.skillsText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      });
      setF({ ...empty, skillsText: "" });
      await reload();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : t("common.error"));
    }
  };

  const changeStatus = async (id: string, status: string) => {
    await api.updateJob(id, { status });
    await reload();
  };

  return (
    <div className="space-y-4">
      <PageHeader title={t("nav.jobs")} />
      <Card>
        <CardHeader>
          <CardTitle>{t("jobs.new")}</CardTitle>
        </CardHeader>
        <CardContent className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <Label>{t("jobs.company")}</Label>
            <Input value={f.company_name} onChange={(e) => set({ company_name: e.target.value })} />
          </div>
          <div>
            <Label>{t("jobs.jobTitle")}</Label>
            <Input value={f.title} onChange={(e) => set({ title: e.target.value })} />
          </div>
          <div>
            <Label>{t("jobs.department")}</Label>
            <Select
              value={f.target_department}
              onChange={(e) => set({ target_department: e.target.value })}
            >
              {DEPARTMENTS.map((d) => (
                <option key={d}>{d}</option>
              ))}
            </Select>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <Label>{t("jobs.minGpa")}</Label>
              <Input
                type="number"
                step="0.1"
                value={f.min_gpa}
                onChange={(e) => set({ min_gpa: Number(e.target.value) })}
              />
            </div>
            <div>
              <Label>{t("jobs.minLang")}</Label>
              <Select
                value={f.min_language_level ?? ""}
                onChange={(e) => set({ min_language_level: e.target.value })}
              >
                {CEFR.map((c) => (
                  <option key={c} value={c}>
                    {c || "—"}
                  </option>
                ))}
              </Select>
            </div>
          </div>
          <div className="col-span-2">
            <Label>{t("jobs.skills")}</Label>
            <Input
              value={f.skillsText}
              onChange={(e) => set({ skillsText: e.target.value })}
              placeholder="CATIA, GD&T, SolidWorks"
            />
          </div>
          <div className="col-span-2">
            <Label>{t("jobs.description")}</Label>
            <Textarea
              value={f.description}
              onChange={(e) => set({ description: e.target.value })}
            />
          </div>
          {err && <p className="col-span-2 text-xs text-red-600">{err}</p>}
          <Button className="col-span-2" onClick={create}>
            {t("jobs.create")}
          </Button>
        </CardContent>
      </Card>

      <h2 className="pt-2 text-sm font-semibold uppercase tracking-wide text-muted">
        {t("jobs.title")}
      </h2>
      {loading && <p className="text-sm text-muted">{t("common.loading")}</p>}
      {data?.map((j) => (
        <Card key={j.id}>
          <CardContent className="flex flex-wrap items-center gap-3 py-3">
            <div className="flex-1">
              <div className="font-medium">
                {j.title} <span className="text-slate-400">— {j.company_name}</span>
              </div>
              <div className="text-xs text-slate-500">
                {j.target_department} · GPA {j.min_gpa}
                {j.min_language_level ? ` · ${j.min_language_level}` : ""}
              </div>
            </div>
            <Badge variant={j.status === "ACTIVE" ? "green" : "default"}>{j.status}</Badge>
            <Select
              className="w-32"
              value={j.status}
              onChange={(e) => changeStatus(j.id, e.target.value)}
            >
              {JOB_STATUSES.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </Select>
            <Link to={`/jobs/${j.id}/candidates`}>
              <Button size="sm" variant="outline">
                {t("jobs.candidates")}
              </Button>
            </Link>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
