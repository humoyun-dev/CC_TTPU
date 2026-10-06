import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  api,
  ApiError,
  errorText,
  CEFR,
  catalogLabel,
  JOB_STATUSES,
  VISIBILITIES,
  type Job,
  type JobBody,
} from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Plus } from "lucide-react";
import { Input, Label, Textarea } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { toast } from "@/components/ui/sonner";
import { ListCapNote } from "@/components/ui/empty";

/* Radix `Select` bo'sh satrni qiymat deb qabul qilmaydi. */
const NONE = "__none__";
import { Badge, Card, CardContent, Register, RegisterRow } from "@/components/ui/card";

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

const splitSkills = (text: string) =>
  text.split(",").map((s) => s.trim()).filter(Boolean);

/**
 * Nomzodlik bosqichlari qatorning o'zida — alohida "Konveyer" sahifasi
 * o'rniga (egasi, 2026-10-05). U har vakansiyani yetti ustunli karta qilib
 * chizardi: ko'pi nol, ish talab qilgani ajralmasdi.
 *
 * Faqat nol bo'lmagan bosqich ko'rsatiladi; chiqish holatlari (rad etdi,
 * bekor) amal talab qilmaydi — ular nomzodlar sahifasida. `ACTION` —
 * xodimdan amal kutilayotgan bosqich: rozilik bergan nomzodni korxonaga
 * yuborish, o'tgan suhbat natijasini yozish. Unga yana ikki signal qo'shiladi:
 * ko'rilmagan korxona fikri va natijasi yozilmagan o'tgan suhbat. Signal
 * faqat FAOL vakansiyada; yon ustundagi son (`/admin/jobs/attention`) aynan
 * shu signallar yig'indisi — belgi va sahifa bir xil narsani sanaydi.
 */
const FLOW = ["INTERNAL", "INVITED", "CONSENTED", "SHARED", "INTERVIEW", "OFFERED", "STARTED"] as const;
const ACTION = new Set<string>(["CONSENTED", "INTERVIEW"]);
const needsAction = (j: Job) =>
  j.status === "ACTIVE" &&
  (Object.entries(j.stage_counts ?? {}).some(([s, n]) => ACTION.has(s) && n > 0) ||
    !!j.feedback_new ||
    !!j.interviews_overdue);

export function Jobs() {
  const { t, i18n } = useTranslation();
  const [formOpen, setFormOpen] = useState(false);
  const [statusFilter, setStatusFilter] = useState("");
  const [visFilter, setVisFilter] = useState("");
  const { data, loading, error, reload } = useApi(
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
  const [f, setF] = useState<JobBody & { skillsText: string; preferredText: string }>({
    ...empty,
    skillsText: "",
    preferredText: "",
  });
  const [err, setErr] = useState("");
  // Qator darajasidagi xatolar: kalit — vakansiya ID'si.
  const [rowErr, setRowErr] = useState<Record<string, string>>({});
  const set = (patch: Partial<typeof f>) => setF((p) => ({ ...p, ...patch }));
  // Kutilayotgan amal: "create" yoki vakansiya ID'si — ikki marta bosish
  // ikki vakansiya / ikki joylash yubormasin (A15).
  const [busy, setBusy] = useState("");

  const create = async () => {
    setErr("");
    setBusy("create");
    try {
      await api.createJob({
        ...f,
        min_language_level: f.min_language_level || null,
        required_skills: splitSkills(f.skillsText),
        preferred_skills: splitSkills(f.preferredText),
      });
      // Yo'nalish BIRINCHISIGA qaytadi, bo'sh satrga emas: avto-tanlash
      // effekti qayta ishlamaydi va "Yaratish" tugmasi o'chib qolardi (A4).
      setF({ ...empty, target_program_id: programs?.[0]?.id ?? "", skillsText: "", preferredText: "" });
      setFormOpen(false);
      await reload();
      toast.success(t("jobs.created"));
    } catch (e) {
      const m = e instanceof ApiError ? e.message : t("common.error");
      setErr(m);
      toast.error(m);
    } finally {
      setBusy("");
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
    setBusy(id);
    try {
      await api.publishJob(id);
      await reload();
    } catch (e) {
      setRowErr((p) => ({
        ...p,
        [id]: e instanceof ApiError ? e.message : t("common.error"),
      }));
    } finally {
      setBusy("");
    }
  };
  const changeStatus = async (id: string, status: string) => {
    setRowErr((p) => ({ ...p, [id]: "" }));
    setBusy(id);
    try {
      await api.updateJob(id, { status });
      await reload();
    } catch (e) {
      // Joylash kabi — xato o'sha qator ostida (yuqoridagi izohga qarang).
      setRowErr((p) => ({ ...p, [id]: errorText(e) }));
    } finally {
      setBusy("");
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title={t("nav.jobs")}
        actions={
          <Dialog open={formOpen} onOpenChange={setFormOpen}>
            <DialogTrigger asChild>
              <Button>
                <Plus />
                {t("jobs.new")}
              </Button>
            </DialogTrigger>
            <DialogContent className="max-w-2xl">
              <DialogHeader>
                <DialogTitle>{t("jobs.new")}</DialogTitle>
              </DialogHeader>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {/* Avval REESTRDAN tanlanadi (nomni o'zi to'ldiradi), yonida — vakansiyada
              ko'rinadigan nom. Ilgari ikkalasi ham "Korxona (reestrdan)" deb atalardi. */}
          <div>
            <Label>{t("jobs.company")}</Label>
            <SelectField
              value={f.company_id ?? NONE}
              onValueChange={(v) => {
                const id = v === NONE ? null : v;
                const picked = companies?.find((c) => c.id === id);
                // `company_name` ham yoziladi: u snapshot (korxona keyin qayta
                // nomlansa, tarixda nima yozilgani ko'rinadi).
                set({ company_id: id, company_name: picked?.name ?? f.company_name });
              }}
              options={[
                { value: NONE, label: t("jobs.noCompany") },
                ...(companies ?? []).map((c) => ({ value: c.id, label: c.name })),
              ]}
            />
          </div>
          <div>
            <Label>{t("jobs.companyName")}</Label>
            <Input value={f.company_name} onChange={(e) => set({ company_name: e.target.value })} />
          </div>
          <div>
            <Label>{t("jobs.jobTitle")}</Label>
            <Input value={f.title} onChange={(e) => set({ title: e.target.value })} />
          </div>
          <div>
            <Label>{t("jobs.program")}</Label>
            <SelectField
              value={f.target_program_id}
              disabled={programsLoading || !programs?.length}
              placeholder={programs?.length ? undefined : t("jobs.programEmpty")}
              onValueChange={(v) => set({ target_program_id: v })}
              options={(programs ?? []).map((pr) => ({ value: pr.id, label: pr.label }))}
            />
          </div>
          <div>
            <Label>{t("jobs.visibility")}</Label>
            <SelectField
              value={f.visibility}
              onValueChange={(v) => set({ visibility: v })}
              options={VISIBILITIES.map((v) => ({
                value: v,
                label: t(`jobs.visibility_${v}`),
              }))}
            />
            {f.visibility === "PRIVATE" && (
              <Alert variant="warning" className="mt-2">
                <AlertDescription>{t("jobs.privateHint")}</AlertDescription>
              </Alert>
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
              <SelectField
                value={f.min_language_level || NONE}
                onValueChange={(v) => set({ min_language_level: v === NONE ? "" : v })}
                options={CEFR.map((c) => ({ value: c || NONE, label: c || "—" }))}
              />
            </div>
          </div>
          <div>
            <Label>{t("jobs.skills")}</Label>
            <Input
              value={f.skillsText}
              onChange={(e) => set({ skillsText: e.target.value })}
              placeholder="CATIA, GD&T, SolidWorks"
            />
          </div>
          <div>
            <Label>{t("jobs.preferredSkills")}</Label>
            <Input
              value={f.preferredText}
              onChange={(e) => set({ preferredText: e.target.value })}
              placeholder="ANSYS, Python"
            />
          </div>
          {/* Server nomlarni katalog orqali bir xil shaklga keltiradi
              ("acad" -> AutoCAD) — talaba bilan solishtirish shunga tayanadi. */}
          <p className="col-span-2 -mt-1 text-xs text-muted-foreground">{t("jobs.skillsHint")}</p>
          <div className="col-span-2">
            <Label>{t("jobs.description")}</Label>
            <Textarea
              value={f.description}
              onChange={(e) => set({ description: e.target.value })}
            />
          </div>
              {err && (
                <Alert variant="destructive" className="col-span-2">
                  <AlertDescription>{err}</AlertDescription>
                </Alert>
              )}
              </div>
              <DialogFooter>
                <DialogClose asChild>
                  <Button variant="outline">{t("common.cancel")}</Button>
                </DialogClose>
                <Button onClick={create} disabled={!f.target_program_id || busy === "create"}>
                  {t("jobs.create")}
                </Button>
              </DialogFooter>
            </DialogContent>
          </Dialog>
        }
      />

      <Card>
        <CardContent className="grid grid-cols-3 items-end gap-3 pt-6">
          <div>
            <Label>{t("jobs.filterStatus")}</Label>
            <SelectField
              value={statusFilter || NONE}
              onValueChange={(v) => setStatusFilter(v === NONE ? "" : v)}
              options={[
                { value: NONE, label: t("jobs.allStatuses") },
                ...JOB_STATUSES.map((st) => ({ value: st, label: t(`jobs.status_${st}`) })),
              ]}
            />
          </div>
          <div>
            <Label>{t("jobs.visibility")}</Label>
            <SelectField
              value={visFilter || NONE}
              onValueChange={(v) => setVisFilter(v === NONE ? "" : v)}
              options={[
                { value: NONE, label: t("jobs.allVisibilities") },
                ...VISIBILITIES.map((v) => ({ value: v, label: t(`jobs.visibility_${v}`) })),
              ]}
            />
          </div>
          <Button variant="outline" onClick={reload}>
            {t("common.refresh")}
          </Button>
        </CardContent>
      </Card>

      {loading && <p className="text-sm text-muted-foreground">{t("common.loading")}</p>}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      <ListCapNote count={data?.length} />
      {/* Registr: vakansiyalar solishtiriladi, shuning uchun qatorlar —
          har biri alohida karta emas. */}
      {data && data.length > 0 && (
        <Register>
          {/* `sort` barqaror: amal kutilayotganlar tepada, qolgani yangi->eski. */}
          {[...data]
            .sort((a, b) => Number(needsAction(b)) - Number(needsAction(a)))
            .map((j) => (
            <RegisterRow key={j.id} className="flex flex-wrap items-center gap-x-3 gap-y-2">
              {/* `basis-60`: tor ekranda boshqaruvlar KEYINGI qatorga o'tadi —
                  aks holda nom ustuni bir-ikki so'z kengligida siqilardi. */}
              <div className="min-w-0 grow basis-60">
                <div className="text-sm font-semibold text-foreground">
                  {j.title} <span className="font-normal text-muted-foreground">— {j.company_name}</span>
                </div>
                {/* Faktlar nuqta zanjiri emas, alohida ustunlar. */}
                <div className="mt-0.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
                  <span>{catalogLabel(j.target_program, i18n.language)}</span>
                  <span>GPA ≥ {j.min_gpa}</span>
                  {j.min_language_level && <span>{j.min_language_level}</span>}
                  {j.visibility === "PRIVATE" && (
                    <Badge>{t("jobs.visibility_PRIVATE")}</Badge>
                  )}
                  {j.channel_message_id && <Badge variant="success">{t("jobs.posted")}</Badge>}
                </div>
                {(FLOW.some((st) => j.stage_counts?.[st]) || !!j.feedback_new || !!j.interviews_overdue) && (
                  <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
                    {FLOW.filter((st) => j.stage_counts?.[st]).map((st) =>
                      ACTION.has(st) && j.status === "ACTIVE" ? (
                        <Badge key={st} variant="signal" className="tabular-nums">
                          {j.stage_counts![st]} · {t(`candidacy.${st}`)}
                        </Badge>
                      ) : (
                        <span key={st}>
                          <span className="font-semibold tabular-nums text-foreground">{j.stage_counts![st]}</span>{" "}
                          {t(`candidacy.${st}`)}
                        </span>
                      ),
                    )}
                    {!!j.feedback_new && (
                      <Badge variant={j.status === "ACTIVE" ? "signal" : "default"} className="tabular-nums">
                        {j.feedback_new} · {t("jobs.signalFeedback")}
                      </Badge>
                    )}
                    {!!j.interviews_overdue && (
                      <Badge variant={j.status === "ACTIVE" ? "signal" : "default"} className="tabular-nums">
                        {j.interviews_overdue} · {t("jobs.signalInterview")}
                      </Badge>
                    )}
                  </div>
                )}
              </div>
              {/* Holat nishoni OLIB TASHLANDI: yonidagi ro'yxat ayni
                  holatni ham ko'rsatadi, ham o'zgartiradi — ikki marta
                  aytish o'rinni egallaydi va qaysi biri haqiqat degan
                  savol tug'diradi. */}
              <SelectField
                size="sm"
                className="w-36"
                value={j.status}
                disabled={busy === j.id}
                onValueChange={(v) => changeStatus(j.id, v)}
                options={JOB_STATUSES.map((s) => ({
                  value: s,
                  label: t(`jobs.status_${s}`),
                }))}
              />
              {/* Tugma FAQAT ommaviy + faol + joylanmagan vakansiyada.
                  Yopiq vakansiyada tugma YO'Q — xodim bosib 409 olmasin.
                  Baribir backend qayta tekshiradi (reja §7). */}
              {j.visibility === "PUBLIC" && j.status === "ACTIVE" && !j.channel_message_id && (
                <Button size="sm" variant="outline" disabled={busy === j.id} onClick={() => publish(j.id)}>
                  {t("jobs.publish")}
                </Button>
              )}
              <Button size="sm" variant="outline" asChild>
                <Link to={`/jobs/${j.id}/candidates`}>{t("jobs.candidates")}</Link>
              </Button>
              {rowErr[j.id] && (
                <span className="w-full text-xs text-destructive">{rowErr[j.id]}</span>
              )}
            </RegisterRow>
          ))}
        </Register>
      )}
    </div>
  );
}
