import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  api,
  ApiError,
  INTERVIEW_FORMATS,
  type Candidate,
  type EmployerFeedback,
  type Interview,
} from "@/lib/api";
import { Badge } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import { fmtDateTime } from "@/lib/utils";

// Suhbat faqat korxonaga TAQDIM ETILGAN nomzod bilan (server ham tekshiradi).
const INTERVIEW_STAGES = ["SHARED", "INTERVIEW", "OFFERED"];

const FEEDBACK_VARIANT: Record<string, "success" | "warning" | "default" | "destructive"> = {
  INTERVIEW: "success",
  INTERESTED: "success",
  NOT_NOW: "warning",
  REJECTED: "destructive",
};

function useAction(onChanged: () => void) {
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setErr("");
    try {
      await fn();
      onChanged();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "error");
    } finally {
      setBusy(false);
    }
  };
  return { err, busy, run };
}

function FeedbackRow({ fb, onChanged }: { fb: EmployerFeedback; onChanged: () => void }) {
  const { t } = useTranslation();
  const { err, busy, run } = useAction(onChanged);
  return (
    <div className="space-y-0.5 py-1.5 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant={FEEDBACK_VARIANT[fb.decision] ?? "default"}>
          {t(`hiring.decision_${fb.decision}`)}
        </Badge>
        {fb.reason_code && <span>{t(`reason.${fb.reason_code}`)}</span>}
        <span className="text-muted-foreground">{fmtDateTime(fb.created_at)}</span>
        {fb.handled_at ? (
          <span className="ml-auto text-muted-foreground">✓ {t("hiring.handled")}</span>
        ) : (
          <Button
            size="sm"
            variant="outline"
            className="ml-auto h-6 px-2 text-xs"
            disabled={busy}
            onClick={() => run(() => api.handleFeedback(fb.id))}
          >
            {t("hiring.markHandled")}
          </Button>
        )}
      </div>
      {fb.comment && <p className="text-foreground">{fb.comment}</p>}
      {fb.proposed_times && (
        <p className="text-primary">
          {t("hiring.proposedTimes")}: {fb.proposed_times}
        </p>
      )}
      {err && <p className="text-destructive">{err}</p>}
    </div>
  );
}

function InterviewRow({ iv, onChanged }: { iv: Interview; onChanged: () => void }) {
  const { t } = useTranslation();
  const { err, busy, run } = useAction(onChanged);
  const [note, setNote] = useState("");
  const [moveTo, setMoveTo] = useState("");
  const open = iv.status === "SCHEDULED";
  const past = new Date(iv.scheduled_at).getTime() < Date.now();
  return (
    <div className="space-y-1 py-1.5 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{fmtDateTime(iv.scheduled_at)}</span>
        <span>{t(`hiring.format_${iv.format}`)}</span>
        {iv.location && <span className="text-muted-foreground">· {iv.location}</span>}
        <Badge
          className="ml-auto"
          variant={iv.status === "DONE" ? "success" : iv.status === "SCHEDULED" ? (past ? "signal" : "default") : "warning"}
        >
          {t(`hiring.status_${iv.status}`)}
        </Badge>
      </div>
      {iv.result_note && <p className="text-foreground">{iv.result_note}</p>}
      {open && (
        <div className="flex flex-wrap items-center gap-1.5">
          {/* O'tgan, lekin natijasi yozilmagan suhbat — ish joyida ham ko'rinadi. */}
          <Input
            className="h-7 w-56 text-xs"
            placeholder={t("hiring.resultNote")}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          {(["DONE", "NO_SHOW", "CANCELLED"] as const).map((st) => (
            <Button
              key={st}
              size="sm"
              variant={st === "DONE" ? "default" : "outline"}
              className="h-7 px-2 text-xs"
              disabled={busy}
              onClick={() =>
                run(() => api.updateInterview(iv.id, { status: st, result_note: note || null }))
              }
            >
              {t(`hiring.action_${st}`)}
            </Button>
          ))}
          <Input
            type="datetime-local"
            className="h-7 w-48 text-xs"
            value={moveTo}
            onChange={(e) => setMoveTo(e.target.value)}
          />
          <Button
            size="sm"
            variant="ghost"
            className="h-7 px-2 text-xs"
            disabled={busy || !moveTo}
            onClick={() => run(() => api.updateInterview(iv.id, { scheduled_at: moveTo }))}
          >
            {t("hiring.reschedule")}
          </Button>
        </div>
      )}
      {err && <p className="text-destructive">{err}</p>}
    </div>
  );
}

/**
 * Ishga olish jarayoni (reja 4-bosqich): korxona fikri va suhbatlar.
 * Korxona fikri nomzodlik holatini O'ZGARTIRMAYDI — koordinator uni ko'rib,
 * natijani o'zi qayd etadi. Suhbat "bo'ldi" deb belgilansa, taqdim etilgan
 * nomzodlik "suhbat" bosqichiga o'tadi.
 */
export function HiringPanel({ row, onChanged }: { row: Candidate; onChanged: () => void }) {
  const { t } = useTranslation();
  const { err, busy, run } = useAction(onChanged);
  const [form, setForm] = useState({ scheduled_at: "", format: "ONSITE", location: "", notes: "" });
  const feedback = row.employer_feedback ?? [];
  const interviews = row.interviews ?? [];
  const canSchedule = INTERVIEW_STAGES.includes(row.candidacy_status);

  return (
    <div className="space-y-3 rounded-md border bg-card p-3 text-sm">
      <div>
        <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
          {t("hiring.feedback")}
        </div>
        {feedback.length === 0 ? (
          <p className="text-xs text-muted-foreground">{t("hiring.noFeedback")}</p>
        ) : (
          <div className="divide-y">
            {feedback.map((fb) => (
              <FeedbackRow key={fb.id} fb={fb} onChanged={onChanged} />
            ))}
          </div>
        )}
      </div>

      <div>
        <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
          {t("hiring.interviews")}
        </div>
        {interviews.length === 0 && (
          <p className="text-xs text-muted-foreground">{t("hiring.noInterviews")}</p>
        )}
        <div className="divide-y">
          {interviews.map((iv) => (
            <InterviewRow key={iv.id} iv={iv} onChanged={onChanged} />
          ))}
        </div>
      </div>

      {canSchedule && (
        <div className="grid grid-cols-1 gap-2 md:grid-cols-5">
          <Input
            type="datetime-local"
            value={form.scheduled_at}
            onChange={(e) => setForm({ ...form, scheduled_at: e.target.value })}
          />
          <SelectField
            value={form.format}
            onValueChange={(v) => setForm({ ...form, format: v })}
            options={INTERVIEW_FORMATS.map((f) => ({ value: f, label: t(`hiring.format_${f}`) }))}
          />
          <Input
            placeholder={t("hiring.location")}
            value={form.location}
            onChange={(e) => setForm({ ...form, location: e.target.value })}
          />
          <Input
            placeholder={t("hiring.notes")}
            value={form.notes}
            onChange={(e) => setForm({ ...form, notes: e.target.value })}
          />
          <Button
            size="sm"
            disabled={busy || !form.scheduled_at}
            onClick={() =>
              run(async () => {
                await api.scheduleInterview(row.application_id, {
                  scheduled_at: form.scheduled_at,
                  format: form.format,
                  location: form.location || null,
                  notes: form.notes || null,
                });
                setForm({ scheduled_at: "", format: "ONSITE", location: "", notes: "" });
              })
            }
          >
            {t("hiring.schedule")}
          </Button>
          <p className="col-span-full text-xs text-muted-foreground">{t("hiring.scheduleHint")}</p>
        </div>
      )}
      {err && <p className="text-xs text-destructive">{err}</p>}
    </div>
  );
}
