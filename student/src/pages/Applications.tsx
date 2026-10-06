import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  api,
  catalogLabel,
  type Doc,
  type MyApplication,
  type PendingQuestion,
  errorText,
} from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Badge, Card, CardContent } from "@/components/ui/card";
import { Alert, AlertDescription, LoadError } from "@/components/ui/alert";
import { Empty } from "@/components/ui/empty";
import { SkeletonRows } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";
import { FileText } from "lucide-react";
import { Checkbox } from "@/components/ui/checkbox";
import { Button } from "@/components/ui/button";
import { fmtDateTime } from "@/lib/utils";

export function Applications() {
  const { t } = useTranslation();
  const { data, loading, error, reload } = useApi(() => api.applications(), []);
  const { data: questions, reload: reloadQuestions } = useApi(
    () => api.pendingFollowups(),
    [],
  );

  return (
    <div className="space-y-4">
      <PageHeader title={t("applications.title")} />
      {/* Kuzatuv savollari ENG YUQORIDA: ular javob kutadi va ro'yxat
          ostida qolib ketmasligi kerak. Pochta orqali kelgan savolda tugma
          yo'q (pochtada inline tugma bo'lmaydi) — talaba aynan shu yerda
          javob beradi. */}
      {(questions?.length ?? 0) > 0 && (
        <div className="space-y-2">
          {questions?.map((q) => (
            <Question
              key={q.token}
              q={q}
              onAnswered={() => {
                reloadQuestions();
                reload();
              }}
            />
          ))}
        </div>
      )}

      {loading && <SkeletonRows rows={3} />}
      {error && <LoadError error={error} onRetry={reload} />}
      {!loading && !error && (data?.length ?? 0) === 0 && (
        <Empty icon={<FileText />} title={t("applications.empty")} />
      )}
      {data && data.length > 0 && (
        <div className="space-y-3">
          {data.map((a) => (
            <Row key={a.id} app={a} onChanged={reload} />
          ))}
        </div>
      )}
    </div>
  );
}

/** Javob kutilayotgan kuzatuv savoli (reja §11). */
function Question({
  q,
  onAnswered,
}: {
  q: PendingQuestion;
  onAnswered: () => void;
}) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const answer = (yes: boolean) => async () => {
    setBusy(true);
    setErr("");
    try {
      await api.answerFollowup(q.token, yes);
      onAnswered();
    } catch (e) {
      // 404 — savol eskirgan (yangi savol yuborilgan yoki xodim qo'lga
      // olgan). Xatoni YASHIRMAYMIZ: talaba nima bo'lganini bilishi kerak.
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card className="border-signal/40 bg-signal/5">
      <CardContent className="space-y-2.5">
        <p className="text-sm font-medium">
          {t(`followup.ask_${q.stage.toLowerCase()}`, {
            company: q.company,
            position: q.position,
          })}
        </p>
        <div className="flex gap-2">
          <Button size="sm" disabled={busy} onClick={answer(true)}>
            {t("followup.yes")}
          </Button>
          <Button size="sm" variant="outline" disabled={busy} onClick={answer(false)}>
            {t("followup.no")}
          </Button>
        </div>
        {err && (
          <Alert variant="destructive">
            <AlertDescription>{err}</AlertDescription>
          </Alert>
        )}
      </CardContent>
    </Card>
  );
}

/**
 * Ariza qatori — tafsilot OCHILGANDA yuklanadi.
 *
 * Nega tafsilot kerak: bu ro'yxatда xodim YUBORGAN TAKLIFLAR ham bor
 * (`invited_at`), va ular yopiq vakansiya bo'lishi mumkin — lentada
 * ko'rinmaydi. Taklifni ko'rgan talaba nima talab qilinayotganini bilmasa
 * taklifga javob bera olmaydi.
 *
 * Yuklash faqat bosilganda: ro'yxat uzun bo'lishi mumkin, har qator uchun
 * alohida so'rov yuborish bekorchi ish.
 */
function Row({ app, onChanged }: { app: MyApplication; onChanged: () => void }) {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  // Javob KUTILAYOTGAN taklif. Faqat shu holatda tugmalar chiqadi — boshqa
  // holatda backend 409 beradi va tugma foydasiz bo'lardi.
  const awaitingAnswer = app.candidacy_status === "INVITED";

  // Ulashishga YAROQLI hujjatlar — faqat taklif javob kutayotganda so'raladi
  // (boshqa qatorlar uchun bu so'rov bekorchi ish bo'lardi).
  const { data: docs } = useApi(
    () =>
      app.candidacy_status === "INVITED"
        ? api.documents().then((d) => d.filter((x) => x.is_shareable))
        : Promise.resolve([] as Doc[]),
    [app.candidacy_status, app.id],
  );
  // Talaba TANLAGAN hujjatlar. Standart — BO'SH: rozilik bilan "CV'mni ham
  // bering" degani bir xil emas (reja §10).
  const [pickedDocs, setPickedDocs] = useState<string[]>([]);
  const toggleDoc = (id: string) =>
    setPickedDocs((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));

  const respond = (accept: boolean) => async () => {
    setBusy(true);
    setErr("");
    try {
      // Rad etishda hujjat YUBORILMAYDI: tanlov qoldiq bo'lib qolgan
      // bo'lsa ham, "yo'q" degan javob bilan hujjat ulashish mantiqsiz.
      await api.respondConsent(app.id, accept, undefined, accept ? pickedDocs : []);
      toast.success(accept ? t("consent.acceptedToast") : t("consent.declinedToast"));
      onChanged();
    } catch (e) {
      const m = errorText(e);
      setErr(m);
      toast.error(m);
    } finally {
      setBusy(false);
    }
  };
  const { data: job, loading, error } = useApi(
    () => (open ? api.job(app.job_id) : Promise.resolve(null)),
    [open, app.job_id],
  );

  return (
    <Card>
      <CardContent className="space-y-2 py-3">
        <div className="flex items-center justify-between">
          <div>
            <div className="font-medium">{app.job_title}</div>
            <div className="text-sm text-muted-foreground">{app.company_name}</div>
            {app.match_score != null && (
              <div className="text-xs text-muted-foreground">
                {t("applications.match")}: {app.match_score}%
              </div>
            )}
          </div>
          {/* Xom enum EMAS: "SHARED" talabaga hech qanday aniq ma'no bermaydi
              va u buni "korxona ko'rdi" deb tushunishi mumkin — aslida faqat
              yuborilgan. Reja §9 aynan shu aralashtirishni taqiqlaydi. */}
          <Badge variant={awaitingAnswer ? "signal" : "default"}>
            {t(`candidacy.${app.candidacy_status}`)}
          </Badge>
        </div>
        {app.next_interview && (
          <p className="rounded-md bg-muted px-2 py-1 text-sm">
            📅 {t("applications.interview")}:{" "}
            <b>{fmtDateTime(app.next_interview.scheduled_at)}</b> ·{" "}
            {app.next_interview.location || t(`applications.format_${app.next_interview.format}`)}
          </p>
        )}

        <Button size="sm" variant="outline" onClick={() => setOpen((v) => !v)}>
          {open ? t("applications.hideDetails") : t("applications.showDetails")}
        </Button>

        {awaitingAnswer && (
          <div className="space-y-2 rounded-lg border border-signal/40 bg-signal/5 p-3">
            <p className="text-sm font-medium">{t("consent.askTitle")}</p>
            <p className="text-xs text-muted-foreground">
              {t("consent.fieldsTitle")}: {t("consent.fieldsList")}
            </p>
            {/* Bekor qilish kafolati CHEGARASI shu yerda aytiladi — keyin
                emas: talaba nimaga rozi bo'layotganini oldin bilishi kerak. */}
            <p className="text-xs text-muted-foreground">{t("consent.revokeWarning")}</p>
            {/* HUJJAT TANLASH — ataylab alohida va ataylab BO'SH boshlanadi.
                Ilgari hujjat ro'yxati hech qachon to'ldirilmasdi, ya'ni
                korxona ko'rinishidagi "hujjatlar" bo'limi HAMISHA bo'sh
                chiqardi: e'lon qilingan imkoniyat aslida ishlamasdi. */}
            {docs != null && docs.length > 0 && (
              <div className="space-y-1.5 rounded-md border bg-card p-2.5">
                <p className="text-xs font-medium">{t("consent.docsTitle")}</p>
                {docs.map((d) => (
                  <label key={d.id} className="flex items-center gap-2 text-xs">
                    <Checkbox
                      checked={pickedDocs.includes(d.id)}
                      onCheckedChange={() => toggleDoc(d.id)}
                    />
                    {t(`doctype.${d.doc_type}`)}
                  </label>
                ))}
                <p className="text-xs text-muted-foreground">{t("consent.docsHint")}</p>
              </div>
            )}
            <div className="flex gap-2">
              <Button size="sm" disabled={busy} onClick={respond(true)}>
                {t("consent.accept")}
              </Button>
              <Button size="sm" variant="outline" disabled={busy} onClick={respond(false)}>
                {t("consent.decline")}
              </Button>
            </div>
            {err && <p className="text-xs text-destructive">{err}</p>}
          </div>
        )}

        {open && loading && <p className="text-xs text-muted-foreground">{t("common.loading")}</p>}
        {/* Vakansiya yopilgan yoki taklif bekor qilingan bo'lsa server 404
            beradi — xatoni yashirmaymiz, aks holda bo'sh blok ochilib qolardi. */}
        {open && error && <p className="text-xs text-destructive">{error}</p>}
        {open && job && (
          <div className="space-y-1 rounded-md border border-border bg-muted p-3">
            {job.target_program && (
              <p className="text-xs text-muted-foreground">
                {catalogLabel(job.target_program, i18n.language)}
              </p>
            )}
            <p className="text-sm text-foreground/80">{job.description}</p>
            <p className="text-xs text-muted-foreground">
              {t("jobs.minGpa")}: {job.min_gpa}
              {job.min_language_level ? ` · ${job.min_language_level}` : ""}
              {job.required_skills.length ? ` · ${job.required_skills.join(", ")}` : ""}
            </p>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
