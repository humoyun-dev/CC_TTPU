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
import { Alert, AlertDescription } from "@/components/ui/alert";
import { ListCapNote } from "@/components/ui/empty";

/** AI o'qigan maydonlar — o'qiladigan ko'rinishda (tartib = muhimlik). */
const AI_FIELDS = [
  "full_name", "extracted_name", "certificate_type", "language_code", "cefr_level",
  "score_or_grade", "organization", "position", "skills", "languages", "education",
  "projects", "summary",
] as const;

/**
 * AI chiqargan ma'lumot. Ilgari xom JSON (`{"raw": {...}}`) edi — koordinator
 * uni o'qimasdi, ma'lumot esa ikki marta (raw + yassi) takrorlanardi.
 * Xom ko'rinish yo'qolmaydi: yopiq bo'limda turadi.
 */
function AiData({ data }: { data: Record<string, unknown> }) {
  const { t } = useTranslation();
  const rows = AI_FIELDS.flatMap((k) => {
    const v = data[k];
    const text = Array.isArray(v) ? v.filter(Boolean).join(", ") : v == null ? "" : String(v);
    return text.trim() ? [[k, text] as const] : [];
  });
  if (!rows.length) {
    return <p className="text-xs text-muted-foreground">{t("review.aiEmpty")}</p>;
  }
  return (
    <div className="space-y-2">
      <dl className="grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1 text-xs">
        {rows.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-muted-foreground">{t(`review.field_${k}`)}</dt>
            <dd className={k === "summary" ? "line-clamp-4" : undefined}>{v}</dd>
          </div>
        ))}
      </dl>
      <details className="text-xs">
        <summary className="cursor-pointer text-muted-foreground">{t("review.rawData")}</summary>
        <pre className="mt-1 max-h-56 overflow-auto rounded-md bg-muted p-2">
          {JSON.stringify(data, null, 2)}
        </pre>
      </details>
    </div>
  );
}

export function Review() {
  const { t } = useTranslation();
  const { data, loading, error, reload } = useApi(() => api.reviewQueue(), []);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [err, setErr] = useState("");

  // Rad etishda `note` — maydonda KO'RINIB turgan qiymat (A1: xodim tegmagan
  // izoh o'chib ketmasin). Tasdiqlashda esa faqat xodim YOZGANI: oldindan
  // to'ldirilgan qiymat AI'ning salbiy sababi ("soxtalik belgilari") bo'lishi
  // mumkin va u tasdiqlangan hujjatda talabaga ko'rinib qolardi.
  const act = async (id: string, status: string, note: string) => {
    setErr("");
    try {
      await api.reviewDoc(id, status, note);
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
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      <ListCapNote count={data?.length} />
      {!loading && !error && (data?.length ?? 0) === 0 && (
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
              <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                {t(`doctype.${d.doc_type}`)}
                {/* Navbatda IKKI xil hujjat bor: AI shubha qilgani va AI tasdiqlab,
                    xodim tasdig'ini kutayotgani — ular bir xil ko'rinmasin. */}
                <Badge variant={d.status === "NEEDS_REVIEW" ? "warning" : "brand"}>
                  {t(`students.docWhy.${d.status}`, { defaultValue: d.status })}
                </Badge>
              </div>
              <Button size="sm" variant="outline" asChild>
                <a href={d.download_url} target="_blank" rel="noreferrer">
                  {t("review.open")}
                </a>
              </Button>
              <div className="overflow-hidden rounded-md border">
                <img
                  src={d.download_url}
                  alt=""
                  className="max-h-72 w-full bg-muted object-contain"
                  // PDF <img> bo'lib chizilmaydi — rasm yiqilsa chegarali QUTI ham
                  // yashiriladi, aks holda bo'sh chiziq bo'lib qolardi.
                  onError={(e) => {
                    const box = e.currentTarget.parentElement;
                    if (box) box.style.display = "none";
                  }}
                />
              </div>
            </div>
            <div className="space-y-2 text-sm">
              <div className="text-xs font-medium text-muted-foreground">{t("review.aiData")}</div>
              <AiData data={(d.ai_extracted_data ?? {}) as Record<string, unknown>} />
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
                <Button size="sm" onClick={() => act(d.id, "AI_VERIFIED", notes[d.id] ?? "")}>
                  {t("review.approve")}
                </Button>
                <Button
                  size="sm"
                  variant="destructive"
                  onClick={() => act(d.id, "REJECTED", notes[d.id] ?? d.review_notes ?? "")}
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
