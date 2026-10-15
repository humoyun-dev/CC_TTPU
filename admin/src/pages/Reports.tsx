import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  api,
  REPORTS,
  REPORTS_WITH_CSV,
  type ExportFormat,
  type ReportPayload,
  errorText,
} from "@/lib/api";
import { courseLabel } from "@/lib/course";
import { useApi } from "@/lib/useApi";
import { Download } from "lucide-react";
import { PageHeader } from "@/components/AppShell";
import { PilotPanel, ShortlistingBody } from "@/components/Pilot";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { InfoTip } from "@/components/ui/tooltip";
import { toast } from "@/components/ui/sonner";

/**
 * Hisobotlar (reja §12).
 *
 * MUHIM: har hisobot ostida `date_field` va `denominator` KO'RSATILADI.
 * Reja §12 aynan shuni talab qiladi ("qaysi hodisa sanasi ishlatilishini va
 * foizlar denominatorini hujjatlashtir") — va bu hujjatda emas, EKRANDA
 * bo'lishi kerak: sonlarni ko'rgan odam hujjatni o'qimaydi.
 *
 * Foiz `null` bo'lsa "—" ko'rsatiladi, 0% EMAS: denominator nol bo'lganda
 * foiz aniqlanmagan va 0% "konversiya nol" degan yolg'on o'qiladi.
 */
export function Reports() {
  const { t } = useTranslation();
  // Birinchi — umumiy hisobot: rahbariyatga beriladigan bitta jadval (0025).
  const [name, setName] = useState<string>("summary");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [groupBy, setGroupBy] = useState("program");
  const [err, setErr] = useState("");

  const params: Record<string, string> = {};
  if (from) params.date_from = from;
  if (to) params.date_to = to;
  if (name === "students") params.group_by = groupBy;

  const { data, loading, error } = useApi(
    () => api.report(name, params),
    [name, from, to, groupBy],
  );

  const download = async (fmt: ExportFormat) => {
    setErr("");
    try {
      await api.downloadReport(name, fmt, params);
      // Yuklab olish BRAUZER ishi: sahifada hech narsa o'zgarmaydi, ya'ni
      // tasdiqsiz xodim "bosildimi?" deb ikkinchi marta bosardi.
      toast.success(t(`reports.${fmt}Done`));
    } catch (e) {
      const m = errorText(e);
      setErr(m);
      toast.error(m);
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader title={t("reports.title")} />

      {/* Hisobot turlari — TABS (Radix), tugmalar qatori emas: bu bitta
          ma'lumotning kesimlari, ya'ni o'zaro istisno tanlov. Klaviatura
          bilan o'q tugmalarida yurish ham shundan keladi. */}
      <Tabs value={name} onValueChange={setName}>
        <TabsList className="flex-wrap">
          {REPORTS.map((r) => (
            <TabsTrigger key={r} value={r}>
              {t(`reports.name_${r}`)}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>

      <Card>
        <CardContent className="flex flex-wrap items-end gap-3">
          <div>
            <Label>{t("reports.from")}</Label>
            <Input
              type="date"
              className="w-40"
              value={from}
              max={to || undefined}
              onChange={(e) => setFrom(e.target.value)}
            />
          </div>
          <div>
            <Label>{t("reports.to")}</Label>
            <Input
              type="date"
              className="w-40"
              value={to}
              min={from || undefined}
              onChange={(e) => setTo(e.target.value)}
            />
          </div>
          {name === "students" && (
            <div>
              <Label>{t("reports.groupBy")}</Label>
              <Tabs value={groupBy} onValueChange={setGroupBy}>
                <TabsList>
                  {["program", "faculty", "course_year", "graduation_year"].map((g) => (
                    <TabsTrigger key={g} value={g}>
                      {t(`reports.group_${g}`)}
                    </TabsTrigger>
                  ))}
                </TabsList>
              </Tabs>
            </div>
          )}
          {(REPORTS_WITH_CSV as readonly string[]).includes(name) && (
            <div className="ml-auto flex flex-wrap gap-2">
              {(["xlsx", "pdf", "csv"] as const).map((fmt) => (
                <Button key={fmt} variant="outline" onClick={() => download(fmt)}>
                  <Download />
                  {fmt === "xlsx" ? "Excel" : fmt.toUpperCase()}
                </Button>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {(err || error) && (
        <Alert variant="destructive">
          <AlertDescription>{err || error}</AlertDescription>
        </Alert>
      )}
      {loading && (
        <Card>
          <CardContent className="space-y-2.5">
            {Array.from({ length: 6 }).map((_, i) => (
              <Skeleton key={i} className="h-5 w-full" />
            ))}
          </CardContent>
        </Card>
      )}

      {data && !loading && name === "pilot" && <PilotPanel data={data} params={params} />}
      {data && !loading && name === "shortlisting" && <ShortlistingBody data={data} />}
      {data && !loading && !["pilot", "shortlisting"].includes(name) && (
        <ReportBody name={name} data={data} />
      )}
    </div>
  );
}

/** Sonlar nimani anglatishini tushuntiruvchi blok — HAR hisobotda. */
function Meta({ data }: { data: ReportPayload }) {
  const { t } = useTranslation();
  const df = data.date_field;
  return (
    <div className="space-y-1 rounded-md border bg-muted p-3 text-xs text-muted-foreground">
      <p className="flex items-center gap-1.5">
        <b>{t("reports.dateField")}:</b>{" "}
        {df === null || df === undefined
          ? t("reports.noDateFilter")
          : typeof df === "string"
            ? df
            : Object.entries(df)
                .map(([k, v]) => `${k} → ${v}`)
                .join(" · ")}
      </p>
      {data.denominator && (
        <p>
          <b>{t("reports.denominator")}:</b> {data.denominator}
        </p>
      )}
      {data.stage_source && (
        <p>
          <b>{t("reports.stageSource")}:</b> {data.stage_source}
        </p>
      )}
      {data.source_split && <p>{data.source_split}</p>}
      {data.caveat && (
        <p className="flex items-start gap-1.5 text-warning">
          <InfoTip>{data.caveat}</InfoTip>
          {data.caveat}
        </p>
      )}
    </div>
  );
}

function pct(v: number | null | undefined) {
  // `null` — denominator nol. "0%" YOZILMAYDI: u yolg'on o'qiladi.
  return v === null || v === undefined ? "—" : `${v}%`;
}

/** Umumiy hisobotning bitta qatori — yorliq backend'dan so'rov tilida keladi. */
type SummaryRow = { section: string; key: string; label: string; value: number | null };

/**
 * Umumiy hisobot — bo'limlar bo'yicha guruhlangan BITTA registr. Kartalarga
 * sochilmaydi: rahbar raqamlarni bir-biri bilan solishtiradi (DESIGN.md,
 * "The Engineering Register"). Qiymat yo'q — "—" (0 emas).
 */
function SummaryBody({ data }: { data: ReportPayload }) {
  const { t } = useTranslation();
  const rows = (data.rows as SummaryRow[] | undefined) ?? [];
  const sections = [...new Set(rows.map((r) => r.section))];
  return (
    <Card>
      <CardContent className="space-y-4">
        <Meta data={data} />
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("reports.summaryMetric")}</TableHead>
              <TableHead className="w-40 text-right">{t("reports.summaryValue")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {sections.map((sec) => [
              <TableRow key={sec} className="bg-muted/60 hover:bg-muted/60">
                <TableCell colSpan={2} className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  {sec}
                </TableCell>
              </TableRow>,
              ...rows
                .filter((r) => r.section === sec)
                .map((r) => (
                  <TableRow key={r.key}>
                    <TableCell>{r.label}</TableCell>
                    <TableCell className="text-right font-medium tabular-nums">
                      {r.value === null || r.value === undefined ? "—" : r.value}
                    </TableCell>
                  </TableRow>
                )),
            ])}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function ReportBody({ name, data }: { name: string; data: ReportPayload }) {
  const { t } = useTranslation();

  if (name === "summary") return <SummaryBody data={data} />;

  if (name === "funnel" && data.stages) {
    const top = data.stages[0]?.count ?? 0;
    return (
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2 text-base">
            {t("reports.name_funnel")}
            <Badge>
              {t("reports.uniqueStudents")}: {String(data.unique_students ?? "—")}
            </Badge>
            <Badge>
              {t("reports.candidacies")}: {String(data.candidacies ?? "—")}
            </Badge>
            <Badge>
              {t("reports.startEvents")}: {String(data.cohort_started ?? "—")}
            </Badge>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          <Meta data={data} />
          {data.stages.map((s, i) => (
            <div key={s.stage} className="flex items-center gap-3 text-sm">
              <span className="w-32 shrink-0 text-xs text-muted-foreground">
                {t(`candidacy.${s.stage}`)}
              </span>
              <div className="h-5 flex-1 overflow-hidden rounded-sm bg-muted">
                {/* Chiziq CHAPDAN o'sadi (`origin-left` + `scaleX`), ya'ni
                    voronka "quyiladi". Kechikish tartibi bosqich tartibi
                    bilan bir xil — ko'z yo'lni ketma-ket kuzatadi. */}
                <div
                  className="h-full origin-left animate-bar-grow bg-primary"
                  style={{
                    width: top ? `${(s.count / top) * 100}%` : "0%",
                    animationDelay: `${i * 60}ms`,
                  }}
                />
              </div>
              <span className="w-24 shrink-0 text-right tabular-nums">
                <span className="font-semibold">{s.count}</span>{" "}
                <span className="text-muted-foreground">{pct(s.pct_of_invited)}</span>
              </span>
            </div>
          ))}
        </CardContent>
      </Card>
    );
  }

  const rows = data.rows;
  if (rows) {
    const cols = rows.length ? Object.keys(rows[0]).filter((k) => k !== "company_id") : [];
    return (
      <Card>
        <CardContent className="space-y-2 py-3">
          <Meta data={data} />
          {!rows.length && <p className="text-sm text-muted-foreground">{t("reports.empty")}</p>}
          {rows.length > 0 && (
            <Table>
              <TableHeader>
                <TableRow>
                  {cols.map((c) => (
                    <TableHead key={c}>
                      {t(`reports.col_${c}`, { defaultValue: c })}
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r, i) => (
                  <TableRow key={i}>
                    {cols.map((c) => (
                      <TableCell key={c} className="tabular-nums">
                        {c.endsWith("_pct")
                          ? pct(r[c] as number | null)
                          : c === "label" && data.group_by === "course_year"
                            ? courseLabel(t, r[c] as string | null) // "5" -> "Bitirgan"
                            : r[c] === null
                              ? "—"
                              : String(r[c])}
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    );
  }

  // `requests` va `unique-counts` — kalit/qiymat ko'rinishi
  return (
    <Card>
      <CardContent className="space-y-2 py-3">
        <Meta data={data} />
        <table className="w-full text-sm">
          <tbody>
            {Object.entries(data)
              .filter(
                ([k, v]) =>
                  !["date_field", "denominator", "caveat", "stage_source", "source_split", "group_field"].includes(k) &&
                  (typeof v === "number" || typeof v === "string" || v === null),
              )
              .map(([k, v]) => (
                <tr key={k} className="border-b border-border/50">
                  <th className="py-1 text-left text-xs font-medium text-muted-foreground">
                    {t(`reports.col_${k}`, { defaultValue: k })}
                  </th>
                  <td className="py-1 tabular-nums">
                    {k.endsWith("_pct") ? pct(v as number | null) : v === null ? "—" : String(v)}
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
        {/* Ichki obyektlar (masalan `by_status`) alohida */}
        {Object.entries(data)
          .filter(([, v]) => v && typeof v === "object" && !Array.isArray(v))
          .filter(([k]) => k !== "date_field")
          .map(([k, v]) => (
            <div key={k}>
              <p className="mt-2 text-xs font-medium text-muted-foreground">
                {t(`reports.col_${k}`, { defaultValue: k })}
              </p>
              <div className="flex flex-wrap gap-2">
                {Object.entries(v as Record<string, unknown>).map(([kk, vv]) => (
                  <Badge key={kk}>
                    {/* Ichma-ich obyekt bo'lsa ham qulamasin (React obyektni chiza olmaydi). */}
                    {k === "by_status" ? t(`requests.status_${kk}`, { defaultValue: kk }) : kk}:{" "}
                    {vv !== null && typeof vv === "object" ? JSON.stringify(vv) : String(vv ?? "—")}
                  </Badge>
                ))}
              </div>
            </div>
          ))}
      </CardContent>
    </Card>
  );
}
