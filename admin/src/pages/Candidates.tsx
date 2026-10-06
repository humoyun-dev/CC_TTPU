import { useState } from "react";
import { useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  api,
  ApiError,
  catalogLabel,
  OUTCOME_SOURCES,
  OUTCOME_STATUSES,
  REASON_CODES,
  REASON_REQUIRED,
  type Candidate,
} from "@/lib/api";
import { courseLabel } from "@/lib/course";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";

/* Radix `Select` bo'sh satrni qiymat deb qabul qilmaydi. */
const NONE = "__none__";
import { Badge, Card, CardContent } from "@/components/ui/card";
import { ExplanationPanel, ExplanationSummary } from "@/components/Explanation";
import { HiringPanel } from "@/components/Hiring";
import { fmtDate } from "@/lib/utils";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { ListCapNote } from "@/components/ui/empty";

export function Candidates() {
  const { t } = useTranslation();
  const { jobId = "" } = useParams();
  const { data, loading, error, reload } = useApi(() => api.candidates(jobId), [jobId]);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [percent, setPercent] = useState<number | null>(null);

  // Kutish oynasi: 1.5s × 240 = 6 daqiqa. Undan keyin kuzatish
  // TO'XTAYDI (saralash fon jarayonda davom etaveradi) — aks holda
  // brauzer worker o'chgan bo'lsa ham abadiy so'rov yuborardi.
  const POLL_MS = 1500;
  const POLL_MAX = 240;

  const run = async () => {
    setBusy(true);
    setMsg("");
    setPercent(null);
    try {
      // FON rejimi: nomzodlar ko'p bo'lsa sinxron yo'l timeout'ga
      // urilardi (qaror BU).
      const queued = await api.shortlistBackground(jobId, 10);
      if (!queued.task_id) throw new Error("task_id yo'q");

      for (let i = 0; i < POLL_MAX; i++) {
        await new Promise((r) => setTimeout(r, POLL_MS));
        const st = await api.shortlistStatus(queued.task_id);

        if (st.state === "PROGRESS") {
          setPercent(st.percent);
          continue;
        }
        if (st.state === "SUCCESS") {
          setPercent(100);
          const r = st.result ?? {};
          // Ilgari inglizcha xom satr edi ("scored 3 · shortlisted 3 · no-AI 0").
          setMsg(
            t("candidates.runResult", {
              scored: r.scored ?? 0,
              shortlisted: r.shortlisted ?? 0,
              noAi: r.skipped_no_ai ?? 0,
            }),
          );
          await reload();
          return;
        }
        if (st.state === "FAILURE") {
          setMsg(st.note ?? t("common.error"));
          return;
        }
        // PENDING: navbatda YOKI bunday task yo'q (Celery ularni
        // ajratmaydi — qaror BV). Sabab: worker o'chgan bo'lishi mumkin.
      }
      setMsg(t("candidates.stillRunning"));
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  const dossier = async () => {
    setMsg("");
    try {
      await api.downloadDossier(jobId);
      await reload();
    } catch (e) {
      setMsg(e instanceof ApiError ? e.message : t("common.error"));
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title={t("candidates.title")}
        actions={
          <div className="flex flex-wrap gap-2">
            <Button size="sm" onClick={run} disabled={busy}>
              {busy && percent !== null
                ? `${t("candidates.run")} ${percent}%`
                : busy
                  ? t("candidates.running")
                  : t("candidates.run")}
            </Button>
            <Button size="sm" variant="outline" onClick={dossier}>
              {t("jobs.dossier")}
            </Button>
          </div>
        }
      />
      {msg && <p className="text-xs text-muted-foreground">{msg}</p>}
      {loading && <p className="text-sm text-muted-foreground">{t("common.loading")}</p>}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      <ListCapNote count={data?.length} />
      {!loading && !error && (data?.length ?? 0) === 0 && (
        <p className="rounded-md border border-border bg-card px-4 py-10 text-center text-sm text-muted-foreground">
          {t("candidates.empty")}
        </p>
      )}
      {data?.map((c, i) => (
        <Row key={c.application_id} row={c} index={i} onChanged={reload} />
      ))}
    </div>
  );
}

function Row({
  row,
  index,
  onChanged,
}: {
  row: Candidate;
  index: number;
  onChanged: () => void;
}) {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = useState(false);
  const [explainOpen, setExplainOpen] = useState(false);
  const [hiringOpen, setHiringOpen] = useState(false);
  // Ko'rilmagan korxona fikri — tugma yonida son: koordinator uni ochmasdan ham ko'rsin.
  const newFeedback = (row.employer_feedback ?? []).filter((f) => !f.handled_at).length;

  return (
    <Card>
      <CardContent className="space-y-1 py-3">
        <div className="flex items-center gap-2">
          <span className="text-muted-foreground/70">{index + 1}.</span>
          <span className="font-medium">{row.student_name}</span>
          <span className="text-xs text-muted-foreground">{row.student_id_number}</span>
          <Badge className="ml-auto">{t(`candidacy.${row.candidacy_status}`)}</Badge>
          {row.match_score != null && (
            <Badge variant="success">
              {t("candidates.score")} {row.match_score}
            </Badge>
          )}
        </div>
        <div className="text-xs text-muted-foreground">
          {catalogLabel(row.program, i18n.language)} · {courseLabel(t, row.course_year)} · GPA{" "}
          {row.current_gpa ?? "—"} ·{" "}
          {row.language_level ?? "—"}
        </div>
        <div className="text-xs text-muted-foreground">
          {t("candidates.skills")}: {row.verified_skills.join(", ") || "—"}
        </div>
        {/* AI izohi XODIM uchun. Korxonaga ketadigan dosyega KIRMAYDI
            (qaror V) — u ichki baho, xodim tasdiqlagan ma'lumot emas. */}
        {row.ai_reasoning && (
          <div className="text-xs text-foreground/80">
            <i>{t("candidates.reasoning")}:</i> {row.ai_reasoning}
            {row.ai_shortlisted_at && (
              <span className="text-muted-foreground">
                {" "}
                ({fmtDate(row.ai_shortlisted_at)})
              </span>
            )}
          </div>
        )}
        {/* Izohli saralash (3-bosqich): qaysi talab bajarilgan, qaysi
            ma'lumot yetishmaydi — qisqa xulosa doim ko'rinadi. */}
        {row.explanation && <ExplanationSummary data={row.explanation} />}
        {explainOpen && row.explanation && (
          <ExplanationPanel
            candidacyId={row.application_id}
            data={row.explanation}
            onChanged={onChanged}
          />
        )}

        {hiringOpen && <HiringPanel row={row} onChanged={onChanged} />}

        <div className="flex flex-wrap gap-2">
          {row.explanation && (
            <Button size="sm" variant="outline" onClick={() => setExplainOpen((v) => !v)}>
              {explainOpen ? t("match.hide") : t("match.show")}
            </Button>
          )}
          <Button size="sm" variant="outline" onClick={() => setHiringOpen((v) => !v)}>
            {t("hiring.open")}
            {newFeedback > 0 && <Badge variant="signal">{newFeedback}</Badge>}
          </Button>
          <Button size="sm" variant="outline" onClick={() => setOpen((v) => !v)}>
            {open ? t("common.cancel") : t("outcome.record")}
          </Button>
        </div>
        {open && (
          <OutcomeForm
            candidacyId={row.application_id}
            onDone={() => {
              setOpen(false);
              onChanged();
            }}
          />
        )}
      </CardContent>
    </Card>
  );
}

/**
 * Qo'lda natija qaydi (reja §9).
 *
 * Server uchta qoidani majburlaydi va forma ularni OLDIN aytadi, keyin emas:
 *   - bosqich o'tkazib yuborilsa sabab majburiy;
 *   - `STARTED` uchun korxona, lavozim va boshlash sanasi majburiy;
 *   - yakunlangan nomzodlik o'zgartirilmaydi.
 */
function OutcomeForm({
  candidacyId,
  onDone,
}: {
  candidacyId: string;
  onDone: () => void;
}) {
  const { t } = useTranslation();
  const { data: companies } = useApi(() => api.companies(), []);
  const [form, setForm] = useState({
    new_status: "INTERVIEW",
    reason: "",
    outcome_source: "STAFF",
    started_on: "",
    started_company_id: "",
    started_position: "",
    reason_code: "",
    offer_position: "",
    offer_salary: "",
    offer_start: "",
  });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const isStarted = form.new_status === "STARTED";
  const isOffer = form.new_status === "OFFERED";
  const needsCode = REASON_REQUIRED.includes(form.new_status);

  const submit = async () => {
    setBusy(true);
    setErr("");
    try {
      await api.recordOutcome(candidacyId, {
        new_status: form.new_status,
        reason: form.reason || null,
        outcome_source: form.outcome_source,
        started_on: isStarted ? form.started_on || null : null,
        started_company_id: isStarted ? form.started_company_id || null : null,
        started_position: isStarted ? form.started_position || null : null,
        reason_code: form.reason_code || null,
        offer_details: isOffer
          ? {
              position: form.offer_position || null,
              salary: form.offer_salary || null,
              start_date: form.offer_start || null,
            }
          : null,
      });
      onDone();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid grid-cols-2 gap-2 rounded-lg border border-border bg-muted p-3 md:grid-cols-3">
      <SelectField
        value={form.new_status}
        onValueChange={(v) => setForm({ ...form, new_status: v })}
        options={OUTCOME_STATUSES.map((s) => ({ value: s, label: t(`candidacy.${s}`) }))}
      />
      <SelectField
        value={form.outcome_source}
        onValueChange={(v) => setForm({ ...form, outcome_source: v })}
        options={OUTCOME_SOURCES.map((s) => ({
          value: s,
          label: t(`outcome.source_${s}`),
        }))}
      />
      <Input
        placeholder={t("outcome.reason") ?? ""}
        value={form.reason}
        onChange={(e) => setForm({ ...form, reason: e.target.value })}
      />

      {/* Rad etish / chiqish sababi KODI (4-bosqich) — tahlil uchun; server
          REJECTED va WITHDRAWN da talab qiladi. */}
      {(needsCode || ["CANCELLED", "DECLINED"].includes(form.new_status)) && (
        <SelectField
          value={form.reason_code || NONE}
          onValueChange={(v) => setForm({ ...form, reason_code: v === NONE ? "" : v })}
          options={[
            { value: NONE, label: t("outcome.reasonCode") },
            ...REASON_CODES.map((c) => ({ value: c, label: t(`reason.${c}`) })),
          ]}
        />
      )}
      {isOffer && (
        <>
          <Input
            placeholder={t("outcome.offerPosition") ?? ""}
            value={form.offer_position}
            onChange={(e) => setForm({ ...form, offer_position: e.target.value })}
          />
          <Input
            placeholder={t("outcome.offerSalary") ?? ""}
            value={form.offer_salary}
            onChange={(e) => setForm({ ...form, offer_salary: e.target.value })}
          />
          <Input
            type="date"
            value={form.offer_start}
            onChange={(e) => setForm({ ...form, offer_start: e.target.value })}
          />
        </>
      )}

      {isStarted && (
        <>
          <Input
            type="date"
            value={form.started_on}
            onChange={(e) => setForm({ ...form, started_on: e.target.value })}
          />
          <SelectField
            value={form.started_company_id || NONE}
            onValueChange={(v) =>
              setForm({ ...form, started_company_id: v === NONE ? "" : v })
            }
            options={[
              { value: NONE, label: t("outcome.company") },
              ...(companies ?? []).map((co) => ({ value: co.id, label: co.name })),
            ]}
          />
          <Input
            placeholder={t("outcome.position") ?? ""}
            value={form.started_position}
            onChange={(e) => setForm({ ...form, started_position: e.target.value })}
          />
          <p className="col-span-full text-xs text-muted-foreground">{t("outcome.startedHint")}</p>
        </>
      )}

      {err && <p className="col-span-full text-xs text-destructive">{err}</p>}
      <div className="col-span-full">
        <Button size="sm" disabled={busy || (needsCode && !form.reason_code)} onClick={submit}>
          {t("outcome.save")}
        </Button>
      </div>
    </div>
  );
}
