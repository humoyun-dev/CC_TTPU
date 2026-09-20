import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  api,
  ApiError,
  REPORTS,
  REPORTS_WITH_CSV,
  type ReportPayload,
} from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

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
  const [name, setName] = useState<string>("funnel");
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

  const download = async () => {
    setErr("");
    try {
      await api.downloadReportCsv(name, params);
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "error");
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader title={t("reports.title")} />

      <div className="flex flex-wrap items-end gap-2">
        {REPORTS.map((r) => (
          <Button
            key={r}
            size="sm"
            variant={r === name ? "default" : "outline"}
            onClick={() => setName(r)}
          >
            {t(`reports.name_${r}`)}
          </Button>
        ))}
      </div>

      <div className="flex flex-wrap items-end gap-2">
        <div>
          <p className="mb-1 text-xs text-muted">{t("reports.from")}</p>
          <Input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        </div>
        <div>
          <p className="mb-1 text-xs text-muted">{t("reports.to")}</p>
          <Input type="date" value={to} onChange={(e) => setTo(e.target.value)} />
        </div>
        {name === "students" && (
          <div>
            <p className="mb-1 text-xs text-muted">{t("reports.groupBy")}</p>
            <div className="flex gap-1">
              {["program", "course_year", "graduation_year"].map((g) => (
                <Button
                  key={g}
                  size="sm"
                  variant={g === groupBy ? "default" : "outline"}
                  onClick={() => setGroupBy(g)}
                >
                  {t(`reports.group_${g}`)}
                </Button>
              ))}
            </div>
          </div>
        )}
        {(REPORTS_WITH_CSV as readonly string[]).includes(name) && (
          <Button size="sm" variant="outline" onClick={download}>
            ↓ CSV
          </Button>
        )}
      </div>

      {err && <p className="text-xs text-danger">{err}</p>}
      {error && <p className="text-sm text-danger">{error}</p>}
      {loading && <p className="text-sm text-muted">{t("common.loading")}</p>}

      {data && <ReportBody name={name} data={data} />}
    </div>
  );
}

/** Sonlar nimani anglatishini tushuntiruvchi blok — HAR hisobotda. */
function Meta({ data }: { data: ReportPayload }) {
  const { t } = useTranslation();
  const df = data.date_field;
  return (
    <div className="space-y-1 rounded-lg bg-canvas p-3 text-xs text-muted">
      <p>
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
      {data.caveat && <p className="text-danger">⚠ {data.caveat}</p>}
    </div>
  );
}

function pct(v: number | null | undefined) {
  // `null` — denominator nol. "0%" YOZILMAYDI: u yolg'on o'qiladi.
  return v === null || v === undefined ? "—" : `${v}%`;
}

function ReportBody({ name, data }: { name: string; data: ReportPayload }) {
  const { t } = useTranslation();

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
              {t("reports.startEvents")}: {String(data.start_events ?? "—")}
            </Badge>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          <Meta data={data} />
          {data.stages.map((s) => (
            <div key={s.stage} className="flex items-center gap-2 text-sm">
              <span className="w-28 shrink-0 text-xs text-muted">
                {t(`candidacy.${s.stage}`)}
              </span>
              <div className="h-4 flex-1 overflow-hidden rounded bg-canvas">
                <div
                  className="h-full bg-brand-600"
                  style={{ width: top ? `${(s.count / top) * 100}%` : "0%" }}
                />
              </div>
              <span className="w-20 shrink-0 text-right tabular-nums">
                {s.count} · {pct(s.pct_of_invited)}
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
          {!rows.length && <p className="text-sm text-muted">{t("reports.empty")}</p>}
          {rows.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-line text-left text-xs text-muted">
                    {cols.map((c) => (
                      <th key={c} className="py-1 pr-3 font-medium">
                        {t(`reports.col_${c}`, { defaultValue: c })}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i} className="border-b border-line/50">
                      {cols.map((c) => (
                        <td key={c} className="py-1 pr-3 tabular-nums">
                          {c.endsWith("_pct")
                            ? pct(r[c] as number | null)
                            : r[c] === null
                              ? "—"
                              : String(r[c])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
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
                <tr key={k} className="border-b border-line/50">
                  <th className="py-1 text-left text-xs font-medium text-muted">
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
              <p className="mt-2 text-xs font-medium text-muted">
                {t(`reports.col_${k}`, { defaultValue: k })}
              </p>
              <div className="flex flex-wrap gap-2">
                {Object.entries(v as Record<string, number>).map(([kk, vv]) => (
                  <Badge key={kk}>
                    {kk}: {vv}
                  </Badge>
                ))}
              </div>
            </div>
          ))}
      </CardContent>
    </Card>
  );
}
