import { useState } from "react";
import { useParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api, ApiError } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Button } from "@/components/ui/button";
import { Badge, Card, CardContent } from "@/components/ui/card";

export function Candidates() {
  const { t } = useTranslation();
  const { jobId = "" } = useParams();
  const { data, loading, reload } = useApi(() => api.candidates(jobId), [jobId]);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const run = async () => {
    setBusy(true);
    setMsg("");
    try {
      const r = await api.shortlist(jobId, 10);
      setMsg(`scored ${r.scored} · shortlisted ${r.shortlisted} · no-AI ${r.skipped_no_ai}`);
      await reload();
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
    <div className="mx-auto max-w-4xl space-y-3 px-4 py-6">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="flex-1 text-lg font-semibold">{t("candidates.title")}</h2>
        <Button size="sm" onClick={run} disabled={busy}>
          {t("candidates.run")}
        </Button>
        <Button size="sm" variant="outline" onClick={dossier}>
          {t("jobs.dossier")}
        </Button>
      </div>
      {msg && <p className="text-xs text-slate-500">{msg}</p>}
      {loading && <p className="text-sm text-slate-500">{t("common.loading")}</p>}
      {!loading && (data?.length ?? 0) === 0 && (
        <p className="text-sm text-slate-400">{t("candidates.empty")}</p>
      )}
      {data?.map((c, i) => (
        <Card key={c.application_id}>
          <CardContent className="space-y-1 py-3">
            <div className="flex items-center gap-2">
              <span className="text-slate-400">{i + 1}.</span>
              <span className="font-medium">{c.student_name}</span>
              <span className="text-xs text-slate-500">{c.student_id_number}</span>
              <Badge className="ml-auto">{c.status}</Badge>
              {c.match_score != null && (
                <Badge variant="green">
                  {t("candidates.score")} {c.match_score}
                </Badge>
              )}
            </div>
            <div className="text-xs text-slate-500">
              {c.department} · GPA {c.current_gpa} · {c.language_level ?? "—"}
            </div>
            <div className="text-xs text-slate-500">
              {t("candidates.skills")}: {c.verified_skills.join(", ") || "—"}
            </div>
            {c.ai_reasoning && (
              <div className="text-xs text-slate-700">
                <i>{t("candidates.reasoning")}:</i> {c.ai_reasoning}
              </div>
            )}
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
