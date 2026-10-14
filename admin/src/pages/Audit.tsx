import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { History } from "lucide-react";
import { errorText } from "@/lib/api";
import { apiAudit, type AuditEntry } from "@/lib/apiAudit";
import { useApi } from "@/lib/useApi";
import { fmtDateTime, localIsoDate } from "@/lib/utils";
import { PageHeader } from "@/components/AppShell";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge, Register, RegisterRow } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Empty } from "@/components/ui/empty";
import { Input, Label, NativeSelect } from "@/components/ui/input";
import { SkeletonRows } from "@/components/ui/skeleton";

/**
 * Faoliyat jurnali (0025) — kim, qachon, nima qildi.
 *
 * Tashkilot uchun: rahbar xodim amallarini (tasdiqlar, hisob o'zgarishlari,
 * 2FA tiklashlar, eksportlar) bitta joyda ko'radi. Toifa — amal kodining
 * prefikslari; amal nomini backend so'rov tilida beradi (`action_label`).
 */
const CATEGORIES: { key: string; prefix: string }[] = [
  { key: "all", prefix: "" },
  { key: "security", prefix: "auth." },
  { key: "staff", prefix: "staff." },
  { key: "approvals", prefix: "approval." },
  { key: "requests", prefix: "request." },
  {
    key: "candidates",
    prefix: "candidacy.,interview.,shortlist.,assessment.,employer_feedback.,followup.",
  },
  { key: "lists", prefix: "list.,employer_link." },
  { key: "documents", prefix: "document." },
  { key: "jobs", prefix: "job.,company." },
  { key: "students", prefix: "student.,registration.,registry." },
  { key: "exports", prefix: "report.,dossier." },
  { key: "catalog", prefix: "catalog." },
];

const PAGE = 50;

/** Tafsilot — qisqa "kalit: qiymat" qatori; uzun qiymat kesiladi. */
function metaLine(meta: Record<string, unknown>): string {
  const parts = Object.entries(meta ?? {})
    .filter(([, v]) => v !== null && v !== undefined && v !== "")
    .map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`);
  const line = parts.join(" · ");
  return line.length > 160 ? `${line.slice(0, 159)}…` : line;
}

export function Audit() {
  const { t } = useTranslation();
  const weekAgo = new Date();
  weekAgo.setDate(weekAgo.getDate() - 7);
  const [cat, setCat] = useState("all");
  const [from, setFrom] = useState(localIsoDate(weekAgo));
  const [to, setTo] = useState(localIsoDate());
  const [more, setMore] = useState<AuditEntry[]>([]);
  const [moreBusy, setMoreBusy] = useState(false);
  const [moreErr, setMoreErr] = useState("");
  const [done, setDone] = useState(false);

  const prefix = CATEGORIES.find((c) => c.key === cat)?.prefix ?? "";
  const params = { prefix, date_from: from, date_to: to, limit: PAGE };
  const first = useApi(() => apiAudit.list({ ...params, offset: 0 }), [prefix, from, to]);

  // Filtr o'zgarsa qo'shimcha sahifalar tashlanadi — eski filtr qatorlari
  // yangisiga aralashmasin.
  useEffect(() => {
    setMore([]);
    setDone(false);
    setMoreErr("");
  }, [prefix, from, to]);

  const rows = [...(first.data ?? []), ...more];
  const canMore = !done && (first.data?.length ?? 0) === PAGE;

  const loadMore = async () => {
    setMoreBusy(true);
    setMoreErr("");
    try {
      const next = await apiAudit.list({ ...params, offset: rows.length });
      setMore((m) => [...m, ...next]);
      if (next.length < PAGE) setDone(true);
    } catch (e) {
      setMoreErr(errorText(e));
    } finally {
      setMoreBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader title={t("audit.title")} subtitle={t("audit.subtitle")} />

      <div className="flex flex-wrap items-end gap-3">
        <div className="w-56 space-y-1.5">
          <Label htmlFor="audit-cat">{t("audit.category")}</Label>
          <NativeSelect id="audit-cat" value={cat} onChange={(e) => setCat(e.target.value)}>
            {CATEGORIES.map((c) => (
              <option key={c.key} value={c.key}>
                {t(`audit.cat_${c.key}`)}
              </option>
            ))}
          </NativeSelect>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="audit-from">{t("reports.from")}</Label>
          <Input
            id="audit-from"
            type="date"
            className="w-40"
            value={from}
            max={to}
            onChange={(e) => setFrom(e.target.value)}
          />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="audit-to">{t("reports.to")}</Label>
          <Input
            id="audit-to"
            type="date"
            className="w-40"
            value={to}
            min={from}
            onChange={(e) => setTo(e.target.value)}
          />
        </div>
      </div>

      {first.error && (
        <Alert variant="destructive">
          <AlertDescription>{first.error}</AlertDescription>
        </Alert>
      )}

      {first.loading && !first.data ? (
        <SkeletonRows rows={6} />
      ) : !rows.length && !first.error ? (
        <Empty icon={<History />} title={t("audit.empty")} description={t("audit.emptyHint")} />
      ) : (
        <Register>
          {rows.map((r, i) => (
            <RegisterRow key={r.id} index={i} className="flex flex-wrap items-start gap-x-4 gap-y-1">
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium">
                  {r.action_label ?? r.action}
                  {r.target_type && (
                    <Badge className="ml-2 align-middle">{t(`audit.target_${r.target_type}`, r.target_type)}</Badge>
                  )}
                </p>
                {metaLine(r.meta) && (
                  <p className="mt-0.5 break-words text-xs text-muted-foreground">{metaLine(r.meta)}</p>
                )}
              </div>
              <div className="shrink-0 text-right text-xs text-muted-foreground">
                <p className="font-medium text-foreground">
                  {r.actor_name ?? r.actor_email ?? t("audit.system")}
                </p>
                <p className="tabular-nums">{fmtDateTime(r.created_at)}</p>
              </div>
            </RegisterRow>
          ))}
        </Register>
      )}

      {moreErr && (
        <Alert variant="destructive">
          <AlertDescription>{moreErr}</AlertDescription>
        </Alert>
      )}
      {canMore && rows.length > 0 && (
        <div className="flex justify-center">
          <Button variant="outline" onClick={loadMore} disabled={moreBusy}>
            {t("audit.more")}
          </Button>
        </div>
      )}
    </div>
  );
}
