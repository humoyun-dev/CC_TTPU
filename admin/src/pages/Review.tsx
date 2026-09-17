import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent } from "@/components/ui/card";

export function Review() {
  const { t } = useTranslation();
  const { data, loading, reload } = useApi(() => api.reviewQueue(), []);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [err, setErr] = useState("");

  const act = async (id: string, status: string) => {
    setErr("");
    try {
      await api.reviewDoc(id, status, notes[id] ?? "");
      await reload();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : t("common.error"));
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader title={t("review.title")} />
      {err && <p className="text-xs text-red-600">{err}</p>}
      {loading && <p className="text-sm text-muted">{t("common.loading")}</p>}
      {!loading && (data?.length ?? 0) === 0 && (
        <p className="rounded-xl border border-dashed border-line bg-surface/50 p-8 text-center text-sm text-muted">
          {t("review.empty")}
        </p>
      )}
      {data?.map((d) => (
        <Card key={d.id}>
          <CardContent className="grid gap-4 py-4 md:grid-cols-2">
            <div className="space-y-2">
              <div className="text-sm font-medium">
                {d.student_name} · {d.student_id_number}
              </div>
              <div className="text-xs text-slate-500">{t(`doctype.${d.doc_type}`)}</div>
              <a href={d.download_url} target="_blank" rel="noreferrer">
                <Button size="sm" variant="outline">
                  {t("review.open")}
                </Button>
              </a>
              <div className="overflow-hidden rounded-md border">
                <img
                  src={d.download_url}
                  alt=""
                  className="max-h-72 w-full bg-slate-50 object-contain"
                  onError={(e) => (e.currentTarget.style.display = "none")}
                />
              </div>
            </div>
            <div className="space-y-2 text-sm">
              <div className="text-xs uppercase text-slate-500">{t("review.aiData")}</div>
              <pre className="max-h-56 overflow-auto rounded-md bg-slate-50 p-2 text-xs">
                {JSON.stringify(d.ai_extracted_data, null, 2)}
              </pre>
              <div className="text-xs text-slate-500">
                {t("review.confidence")}: {d.ai_confidence_score ?? "—"}
                {d.ai_anomaly_detected ? " · ⚠︎" : ""}
              </div>
              <Input
                placeholder={t("review.notes")}
                value={notes[d.id] ?? d.review_notes ?? ""}
                onChange={(e) => setNotes((p) => ({ ...p, [d.id]: e.target.value }))}
              />
              <div className="flex gap-2">
                <Button size="sm" onClick={() => act(d.id, "AI_VERIFIED")}>
                  {t("review.approve")}
                </Button>
                <Button
                  size="sm"
                  variant="destructive"
                  onClick={() => act(d.id, "REJECTED")}
                >
                  {t("review.reject")}
                </Button>
              </div>
            </div>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
