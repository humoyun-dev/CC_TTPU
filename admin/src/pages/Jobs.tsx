import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  api,
  ApiError,
  CEFR,
  catalogLabel,
  JOB_STATUSES,
  VISIBILITIES,
  type JobBody,
} from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Input, Label, Select, Textarea } from "@/components/ui/input";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const empty: JobBody = {
  company_name: "",
  company_id: null,
  title: "",
  target_program_id: "",
  min_gpa: 3,
  min_language_level: "",
  required_skills: [],
  description: "",
  // Standart OMMAVIY — yopiqlik ANIQ tanlanadi, tasodifan emas.
  visibility: "PUBLIC",
  headcount: null,
  deadline: null,
  region_id: null,
  work_mode: null,
};

export function Jobs() {
  const { t, i18n } = useTranslation();
  const [statusFilter, setStatusFilter] = useState("");
  const [visFilter, setVisFilter] = useState("");
  const { data, loading, reload } = useApi(
    () => api.jobs({ status: statusFilter || undefined, visibility: visFilter || undefined }),
    [statusFilter, visFilter],
  );
  const { data: companies } = useApi(() => api.companies(), []);
  // Yo'nalishlar katalogdan — ro'yxat har yili o'zgarishi mumkin.
  const { data: programs, loading: programsLoading } = useApi(() => api.programs(), []);
  // Ro'yxat kelgach birinchisini tanlaymiz. Busiz `<Select>` brauzerda birinchi
  // variantni KO'RSATADI, lekin holat bo'sh qolib, tugma o'chib turardi.
  useEffect(() => {
    if (programs?.length && !f.target_program_id) {
      set({ target_program_id: programs[0].id });
    }
  }, [programs]);
  const [f, setF] = useState<JobBody & { skillsText: string }>({ ...empty, skillsText: "" });
  const [err, setErr] = useState("");
  // Qator darajasidagi xatolar: kalit — vakansiya ID'si.
  const [rowErr, setRowErr] = useState<Record<string, string>>({});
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

  // Kanalga joylash. Xato MATNI ko'rsatiladi: backend 409/502/503 ni sabab
  // bilan qaytaradi ("yopiq vakansiya", "allaqachon joylangan", "kanal
  // sozlanmagan") va xodim nima qilishini bilishi kerak.
  //
  // XATO O'SHA QATOR OSTIDA chiziladi, formaning `err` ida EMAS:
  // brauzer sinovida 503 xabari ro'yxatdan YUQORIDAGI yaratish formasida
  // chiqdi va uzun ro'yxatda xodim uni umuman ko'rmasdi — tugma
  // "ishlamayapti" degan taassurot qolardi.
  const publish = async (id: string) => {
    setRowErr((p) => ({ ...p, [id]: "" }));
    try {
      await api.publishJob(id);
      await reload();
    } catch (e) {
      setRowErr((p) => ({
        ...p,
        [id]: e instanceof ApiError ? e.message : t("common.error"),
      }));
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
            <Label>{t("jobs.program")}</Label>
            <Select
              value={f.target_program_id}
              disabled={programsLoading || !programs?.length}
              onChange={(e) => set({ target_program_id: e.target.value })}
            >
              {!programs?.length && <option value="">{t("jobs.programEmpty")}</option>}
              {programs?.map((pr) => (
                <option key={pr.id} value={pr.id}>
                  {pr.label}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label>{t("jobs.company")}</Label>
            <Select
              value={f.company_id ?? ""}
              onChange={(e) => {
                const id = e.target.value || null;
                const picked = companies?.find((c) => c.id === id);
                // `company_name` ham yoziladi: u snapshot (korxona keyin qayta
                // nomlansa, tarixda nima yozilgani ko'rinadi).
                set({ company_id: id, company_name: picked?.name ?? f.company_name });
              }}
            >
              <option value="">{t("jobs.noCompany")}</option>
              {companies?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label>{t("jobs.visibility")}</Label>
            <Select value={f.visibility} onChange={(e) => set({ visibility: e.target.value })}>
              {VISIBILITIES.map((v) => (
                <option key={v} value={v}>
                  {t(`jobs.visibility_${v}`)}
                </option>
              ))}
            </Select>
            {f.visibility === "PRIVATE" && (
              <p className="mt-1 text-xs text-warning">{t("jobs.privateHint")}</p>
            )}
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <Label>{t("jobs.headcount")}</Label>
              <Input
                type="number"
                min={1}
                value={f.headcount ?? ""}
                onChange={(e) => set({ headcount: e.target.value ? Number(e.target.value) : null })}
              />
            </div>
            <div>
              <Label>{t("jobs.deadline")}</Label>
              <Input
                type="date"
                value={f.deadline ?? ""}
                onChange={(e) => set({ deadline: e.target.value || null })}
              />
            </div>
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
          <Button className="col-span-2" onClick={create} disabled={!f.target_program_id}>
            {t("jobs.create")}
          </Button>
        </CardContent>
      </Card>

      <h2 className="pt-2 text-sm font-semibold uppercase tracking-wide text-muted">
        {t("jobs.title")}
      </h2>
      <Card>
        <CardContent className="grid grid-cols-3 items-end gap-3 pt-6">
          <div>
            <Label>{t("jobs.filterStatus")}</Label>
            <Select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">{t("jobs.allStatuses")}</option>
              {JOB_STATUSES.map((st) => (
                <option key={st} value={st}>
                  {st}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label>{t("jobs.visibility")}</Label>
            <Select value={visFilter} onChange={(e) => setVisFilter(e.target.value)}>
              <option value="">{t("jobs.allVisibilities")}</option>
              {VISIBILITIES.map((v) => (
                <option key={v} value={v}>
                  {t(`jobs.visibility_${v}`)}
                </option>
              ))}
            </Select>
          </div>
          <Button variant="outline" onClick={reload}>
            {t("common.refresh")}
          </Button>
        </CardContent>
      </Card>

      {loading && <p className="text-sm text-muted">{t("common.loading")}</p>}
      {data?.map((j) => (
        <Card key={j.id}>
          <CardContent className="flex flex-wrap items-center gap-3 py-3">
            <div className="flex-1">
              <div className="font-medium">
                {j.title} <span className="text-slate-400">— {j.company_name}</span>
              </div>
              <div className="text-xs text-slate-500">
                {catalogLabel(j.target_program, i18n.language)} · GPA {j.min_gpa}
                {j.visibility === "PRIVATE" && (
                  <Badge className="ml-2">{t("jobs.visibility_PRIVATE")}</Badge>
                )}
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
            {/* Tugma FAQAT ommaviy + faol + joylanmagan vakansiyada.
                Yopiq vakansiyada tugma YO'Q — xodim bosib 409 olmasin.
                Baribir backend qayta tekshiradi (reja §7). */}
            {j.visibility === "PUBLIC" && j.status === "ACTIVE" && !j.channel_message_id && (
              <Button size="sm" variant="outline" onClick={() => publish(j.id)}>
                {t("jobs.publish")}
              </Button>
            )}
            {j.channel_message_id && <Badge variant="green">{t("jobs.posted")}</Badge>}
            {rowErr[j.id] && (
              <span className="w-full text-xs text-danger">{rowErr[j.id]}</span>
            )}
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
