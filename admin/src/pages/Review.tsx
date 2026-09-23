import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Input } from "@/components/ui/input";
import { Badge, Card, CardContent } from "@/components/ui/card";
import { DocChecks } from "@/components/DocChecks";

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
      {err && <p className="text-xs text-destructive">{err}</p>}
      {loading && <SkeletonRows rows={2} />}
      {!loading && (data?.length ?? 0) === 0 && (
        <p className="rounded-md border border-border bg-card px-4 py-10 text-center text-sm text-muted-foreground">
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
              <div className="text-xs text-muted-foreground">{t(`doctype.${d.doc_type}`)}</div>
              <a href={d.download_url} target="_blank" rel="noreferrer">
                <Button size="sm" variant="outline">
                  {t("review.open")}
                </Button>
              </a>
              <div className="overflow-hidden rounded-md border">
                <img
                  src={d.download_url}
                  alt=""
                  className="max-h-72 w-full bg-muted object-contain"
                  onError={(e) => (e.currentTarget.style.display = "none")}
                />
              </div>
            </div>
            <div className="space-y-2 text-sm">
              <div className="text-xs font-medium text-muted-foreground">{t("review.aiData")}</div>
              <pre className="max-h-56 overflow-auto rounded-md bg-muted p-2 text-xs">
                {JSON.stringify(d.ai_extracted_data, null, 2)}
              </pre>
              <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                <span>
                  {t("review.confidence")}: {d.ai_confidence_score ?? "—"}
                </span>
                {/* Anomaliya — MA'LUMOT, bezak emas: emoji o'rniga teg, lekin
                    belgining o'zi qoladi (tekshiruvchi buni ko'rishi shart). */}
                {d.ai_anomaly_detected && <Badge variant="destructive">{t("review.anomaly")}</Badge>}
              </div>
              <DocChecks checks={d.checks} />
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
