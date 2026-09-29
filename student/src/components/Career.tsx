import { useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  api,
  ApiError,
  type CareerTask,
  type CvReview as CvReviewData,
  type MatchItem,
  type NextSteps as NextStepsData,
  type Preparation,
  type StudentExplanation,
} from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Markdown } from "@/components/Markdown";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { SkeletonRows } from "@/components/ui/skeleton";

/**
 * Keyingi qadamlar (reja 5-bosqich) — har biri SABABI bilan. Matnlar serverda
 * talaba tilida tayyorlanadi (bot ham aynan shuni ko'rsatadi).
 */
/** Reestrda tasdiqlanmagan talaba ariza bera olmaydi (server 403). Egasi qoidasi:
 *  ishlamaydigan tugma/forma ko'rinmasin — sabab «Keyingi qadamlar»da. */
export function useNextSteps() {
  const { data } = useApi(() => api.nextSteps(), []);
  return { next: data, locked: !!data?.steps.some((s) => s.key === "verify_identity") };
}

export function NextSteps({ limit, data: given }: { limit?: number; data?: NextStepsData }) {
  const { t } = useTranslation();
  // `given` — ota sahifa allaqachon olgan bo'lsa ikkinchi so'rov ketmaydi.
  const { data, loading } = useApi(() => (given ? Promise.resolve(given) : api.nextSteps()), []);
  if (loading) return <SkeletonRows rows={2} />;
  if (!data || data.steps.length === 0) return null;
  const steps = limit ? data.steps.slice(0, limit) : data.steps;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          {t("career.nextSteps")}
          <Badge className="ml-auto">{t("career.completeness", { p: data.completeness })}</Badge>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-2">
        {steps.map((s) => (
          <div key={s.key} className="rounded-md border p-2.5">
            <div className="flex items-start gap-2">
              <p className="flex-1 text-sm font-medium text-foreground">{s.title}</p>
              {s.action.startsWith("/") && (
                <Button size="sm" variant="outline" className="h-7 shrink-0" asChild>
                  <Link to={s.action}>{t("career.go")}</Link>
                </Button>
              )}
            </div>
            {/* NEGA — talaba tavsiyaning sababini tushunsin (qabul mezoni). */}
            <p className="mt-0.5 text-xs text-muted-foreground">{s.reason}</p>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

const STATUS_VARIANT: Record<string, "success" | "warning" | "default" | "destructive"> = {
  MET: "success",
  CLAIMED: "warning",
  UNKNOWN: "default",
  NOT_MET: "destructive",
};

function Requirements({ data }: { data: StudentExplanation }) {
  const { t } = useTranslation();
  const label = (it: MatchItem) => (it.kind === "RULE" ? t(`career.rule_${it.label}`) : it.label);
  return (
    <div className="divide-y rounded-md border">
      {[...data.rules, ...data.skills].map((it) => (
        <div key={it.key} className="flex flex-wrap items-center gap-2 px-2.5 py-1.5 text-sm">
          <span className="font-medium">{label(it)}</span>
          {it.kind === "PREFERRED" && (
            <span className="text-xs text-muted-foreground">{t("career.preferred")}</span>
          )}
          {it.required != null && (
            <span className="text-xs text-muted-foreground">
              {t("career.required")}: {it.required}
              {it.actual != null ? ` · ${t("career.yours")}: ${it.actual}` : ""}
            </span>
          )}
          <Badge className="ml-auto" variant={STATUS_VARIANT[it.status] ?? "default"}>
            {t(`career.status_${it.status}`)}
          </Badge>
        </div>
      ))}
    </div>
  );
}

function Tasks({ tasks }: { tasks: CareerTask[] }) {
  const { t } = useTranslation();
  if (!tasks.length) return <p className="text-sm text-muted-foreground">{t("career.noTasks")}</p>;
  return (
    <ul className="space-y-1.5">
      {tasks.map((task, i) => (
        <li key={`${task.kind}-${task.skill ?? i}`} className="rounded-md bg-muted px-2.5 py-1.5">
          <p className="text-sm font-medium">{task.title}</p>
          <p className="text-xs text-muted-foreground">{task.reason}</p>
        </li>
      ))}
    </ul>
  );
}

/** Tanlangan vakansiyaga tayyorgarlik: talablar, vazifalar, maslahat. */
export function Prepare({ jobId }: { jobId: string }) {
  const { t } = useTranslation();
  const { data, loading, error } = useApi<Preparation>(() => api.prepare(jobId), [jobId]);
  if (loading) return <SkeletonRows rows={3} />;
  if (error || !data) return <p className="text-xs text-destructive">{error || t("common.error")}</p>;
  return (
    <div className="mt-2 w-full space-y-3 rounded-md border bg-card p-3">
      <div>
        <p className="mb-1 text-xs font-medium uppercase text-muted-foreground">{t("career.requirements")}</p>
        <Requirements data={data.explanation} />
      </div>
      <div>
        <p className="mb-1 text-xs font-medium uppercase text-muted-foreground">{t("career.tasks")}</p>
        <Tasks tasks={data.tasks} />
      </div>
      {data.tips && (
        <div className="text-sm">
          <p className="mb-1 text-xs font-medium uppercase text-muted-foreground">{t("career.tips")}</p>
          <Markdown text={data.tips} />
        </div>
      )}
      <Button size="sm" variant="outline" asChild>
        <Link to={`/assistant?job=${jobId}`}>{t("career.practice")}</Link>
      </Button>
    </div>
  );
}

/**
 * CV tahlili — uch ALOHIDA baho (reja AI talabi): AI nimani o'qidi, CV sifati
 * bo'yicha tavsiya va (vakansiya tanlansa) moslik. AI CV matnini YOZMAYDI.
 */
export function CvReview() {
  const { t } = useTranslation();
  const { data: jobs } = useApi(() => api.jobs(), []);
  const [jobId, setJobId] = useState("");
  const [data, setData] = useState<CvReviewData | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const run = async () => {
    setBusy(true);
    setErr("");
    try {
      setData(await api.cvReview(jobId || null));
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("career.cvReview")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        <p className="text-xs text-muted-foreground">{t("career.cvReviewHint")}</p>
        <div className="flex flex-wrap gap-2">
          <select
            className="h-9 min-w-56 flex-1 rounded-md border bg-background px-2 text-sm"
            value={jobId}
            onChange={(e) => setJobId(e.target.value)}
          >
            <option value="">{t("career.noJob")}</option>
            {(jobs ?? []).map((j) => (
              <option key={j.id} value={j.id}>
                {j.title} — {j.company_name}
              </option>
            ))}
          </select>
          <Button size="sm" disabled={busy} onClick={run}>
            {busy ? t("common.loading") : t("career.runCvReview")}
          </Button>
        </div>
        {err && <p className="text-xs text-destructive">{err}</p>}

        {data?.steps?.map((s) => (
          <p key={s.key} className="rounded-md bg-muted px-2.5 py-1.5">
            <b>{s.title}</b> — {s.reason}
          </p>
        ))}

        {data?.extraction && (
          <div>
            <p className="mb-1 text-xs font-medium uppercase text-muted-foreground">
              {t("career.extracted")}
            </p>
            <p className="text-xs text-muted-foreground">{t("career.extractedHint")}</p>
            <div className="mt-1 flex flex-wrap gap-1">
              {data.extraction.skills.map((s) => (
                <Badge key={s}>{s}</Badge>
              ))}
            </div>
            {data.extraction.education.length > 0 && (
              <p className="mt-1 text-xs">{data.extraction.education.join("; ")}</p>
            )}
          </div>
        )}

        {data?.quality && (
          <div className="space-y-2">
            <p className="text-xs font-medium uppercase text-muted-foreground">{t("career.quality")}</p>
            <p>{data.quality.summary}</p>
            {data.quality.issues.map((is, i) => (
              <div key={i} className="rounded-md border p-2">
                <p className="text-xs text-muted-foreground">{t(`career.section_${is.section}`, is.section)}</p>
                <p className="text-sm">{is.problem}</p>
                <p className="text-sm text-primary">→ {is.suggestion}</p>
              </div>
            ))}
            {data.quality.skills_to_highlight.length > 0 && (
              <p className="text-xs">
                {t("career.highlight")}: <b>{data.quality.skills_to_highlight.join(", ")}</b>
              </p>
            )}
            {data.quality.skills_to_learn.length > 0 && (
              <p className="text-xs">
                {t("career.learn")}: <b>{data.quality.skills_to_learn.join(", ")}</b>
              </p>
            )}
          </div>
        )}
        {data && data.document && !data.quality && !data.steps?.length && (
          <p className="text-xs text-muted-foreground">{t("career.aiUnavailable")}</p>
        )}

        {data?.fit && (
          <div className="space-y-2">
            <p className="text-xs font-medium uppercase text-muted-foreground">{t("career.fit")}</p>
            <Requirements data={data.fit} />
            <Tasks tasks={data.tasks} />
          </div>
        )}
      </CardContent>
    </Card>
  );
}
