import { useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import {
  CalendarDays,
  ChevronDown,
  FileText,
  Percent,
  RefreshCw,
  Sparkles,
  TriangleAlert,
  UserCheck,
  Users,
  X,
} from "lucide-react";
import { api, errorText, type Coverage, type CourseCoverage, type CoverageInsight } from "@/lib/api";
import { courseLabel } from "@/lib/course";
import { useApi } from "@/lib/useApi";
import { cn, fmtDate } from "@/lib/utils";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { NativeSelect } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

/**
 * Arizalar qamrovi — bosh sahifaning birinchi bo'limi (egasi, 2026-10-05).
 *
 * Namuna — "So'rovnoma tahlili" ekrani, xuddi shu TARTIBDA: umumiy
 * ko'rsatkichlar tasmasi → kurslar kartalari (qamrov halqasi bilan) →
 * yo'nalishlar kesimi (karta ostida ochiladi) → AI xulosa. "Ishtirok" bu
 * yerda — tanlangan o'quv yilida ariza YUBORGAN talaba.
 *
 * Jami — dekanat reestridan; bitirganlar reestrda yo'q, shuning uchun ularning
 * jami va qamrovi "—" (noma'lum, 0% emas). Rang: halqa va sonlar Turin ko'kida —
 * to'q sariq bu yerda yo'q, chunki bu ko'rsatkich, "amal qiling" emas.
 */
const TYPES = ["JOB", "INTERNSHIP", "TRAINEESHIP"] as const;

export function RequestsCoverage({ refresh = 0 }: { refresh?: number }) {
  const { t, i18n } = useTranslation();
  const [year, setYear] = useState<number | undefined>(undefined);
  const [open, setOpen] = useState<number | null>(null);
  const q = useApi(() => api.requestsCoverage(year), [year, i18n.language, refresh]);
  // Yil almashganda eski ma'lumot (xira) turadi — tanlov va kartalar sakramaydi.
  const last = useRef<Coverage | null>(null);
  if (q.data) last.current = q.data;
  const data = q.data ?? last.current;
  const stale = !q.data && !!last.current;
  const detailRef = useRef<HTMLElement>(null);

  const nf = (n: number | null | undefined) => (n == null ? "—" : n.toLocaleString(i18n.language));
  const pct = (n: number | null | undefined) => (n == null ? "—" : `${n.toLocaleString(i18n.language)}%`);

  const cards = (data?.courses ?? []).filter((c) => c.course != null);
  const unknown = data?.courses.find((c) => c.course == null);
  const selected = cards.find((c) => c.course === open) ?? null;

  useEffect(() => {
    if (selected) detailRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [selected?.course]);

  const pickYear = (y: number) => {
    setOpen(null);
    setYear(y);
  };

  return (
    <section aria-labelledby="cov-title" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h2 id="cov-title" className="text-sm font-semibold">
            {t("cov.title")}
          </h2>
          <p className="mt-0.5 max-w-[68ch] text-[13px] text-muted-foreground">{t("cov.subtitle")}</p>
        </div>
        <label className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
          <CalendarDays className="size-4" aria-hidden="true" />
          <span className="sr-only">{t("cov.year")}</span>
          <NativeSelect
            className="w-52"
            value={data?.year ?? ""}
            disabled={!data}
            onChange={(e) => pickYear(Number(e.target.value))}
          >
            {(data?.years ?? []).map((y) => (
              <option key={y} value={y}>
                {t("cov.yearOption", { from: y, to: y + 1 })}
              </option>
            ))}
          </NativeSelect>
        </label>
      </div>

      {q.error && !data ? (
        <Alert variant="warning">
          <TriangleAlert />
          <AlertTitle>{t("dash.loadFailed")}</AlertTitle>
          <AlertDescription>
            <p>{q.error}</p>
            <Button variant="outline" size="sm" className="mt-1" onClick={q.reload}>
              <RefreshCw />
              {t("dash.retry")}
            </Button>
          </AlertDescription>
        </Alert>
      ) : !data ? (
        <div className="space-y-3">
          <Skeleton className="h-[92px] w-full" />
          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
            {Array.from({ length: 5 }, (_, i) => (
              <Skeleton key={i} className="h-72" />
            ))}
          </div>
        </div>
      ) : (
        <div className={cn("space-y-4 transition-opacity", stale && "opacity-60")} aria-busy={stale}>
          <div>
            <div className="grid grid-cols-2 overflow-hidden rounded-lg border bg-card shadow-xs lg:grid-cols-4">
              <Kpi icon={<Users />} label={t("cov.kpiTotal")} value={nf(data.kpi.registry_total)} />
              <Kpi
                icon={<UserCheck />}
                label={t("cov.kpiRegistered")}
                value={nf(data.kpi.registered)}
                className="border-l"
              />
              <Kpi
                icon={<FileText />}
                label={t("cov.kpiApplicants")}
                value={nf(data.kpi.applicants)}
                className="border-t lg:border-t-0 lg:border-l"
              />
              <Kpi
                icon={<Percent />}
                label={t("cov.kpiCoverage")}
                value={pct(data.kpi.coverage)}
                className="border-t border-l lg:border-t-0"
                accent
              />
            </div>
            <p className="mt-1.5 text-[11px] text-muted-foreground">
              {data.registry_updated_at
                ? t("cov.source", { date: fmtDate(data.registry_updated_at) })
                : t("cov.sourceNoRegistry")}
            </p>
          </div>

          <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
            {cards.map((c) => (
              <CourseCard
                key={c.course}
                c={c}
                nf={nf}
                pct={pct}
                active={open === c.course}
                onToggle={() => setOpen(open === c.course ? null : c.course)}
              />
            ))}
          </div>
          {unknown && (
            <p className="text-xs text-muted-foreground">
              {t("cov.unknownCourse", {
                total: nf(unknown.total),
                registered: nf(unknown.registered),
                applicants: nf(unknown.applicants),
              })}
            </p>
          )}

          {selected && (
            <section
              id="cov-detail"
              ref={detailRef}
              aria-labelledby="cov-detail-title"
              className="animate-page-in scroll-mt-4 overflow-hidden rounded-lg border bg-card shadow-xs"
            >
              <div className="flex items-start justify-between gap-3 border-b px-4 py-3">
                <div className="min-w-0">
                  <h3 id="cov-detail-title" className="text-sm font-semibold">
                    {t("cov.byProgramme", { course: courseLabel(t, selected.course) })}
                  </h3>
                  <p className="mt-0.5 text-xs text-muted-foreground">{t("cov.byProgrammeHint")}</p>
                </div>
                <Button variant="ghost" size="icon" aria-label={t("cov.hideDetails")} onClick={() => setOpen(null)}>
                  <X />
                </Button>
              </div>
              {selected.programmes.length ? (
                <ProgrammeTable c={selected} nf={nf} />
              ) : (
                <p className="px-4 py-6 text-sm text-muted-foreground">{t("cov.noProgrammes")}</p>
              )}
            </section>
          )}

          <Insight key={data.year} year={data.year} />
        </div>
      )}
    </section>
  );
}

function Kpi({
  icon,
  label,
  value,
  className,
  accent,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  className?: string;
  accent?: boolean;
}) {
  return (
    <div className={cn("min-w-0 space-y-2 p-4", className)}>
      <div className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground [&_svg]:size-3.5 [&_svg]:shrink-0">
        {icon}
        <span className="truncate">{label}</span>
      </div>
      <div className={cn("text-3xl font-semibold leading-none tabular-nums", accent && "text-primary")}>
        {value}
      </div>
    </div>
  );
}

function CourseCard({
  c,
  nf,
  pct,
  active,
  onToggle,
}: {
  c: CourseCoverage;
  nf: (n: number | null | undefined) => string;
  pct: (n: number | null | undefined) => string;
  active: boolean;
  onToggle: () => void;
}) {
  const { t } = useTranslation();
  return (
    <div
      className={cn(
        "flex min-w-0 flex-col rounded-lg border bg-card p-4 shadow-xs transition-[border-color,box-shadow]",
        active && "border-primary ring-1 ring-primary",
      )}
    >
      <h3 className="text-[13px] font-semibold">{courseLabel(t, c.course)}</h3>
      <Ring value={c.coverage} label={pct(c.coverage)} />
      <dl className="space-y-1.5 text-[13px]">
        <Fact
          icon={<Users />}
          label={t("cov.total")}
          value={nf(c.total)}
          title={c.total == null ? t("cov.notInRegistry") : undefined}
        />
        <Fact icon={<UserCheck />} label={t("cov.registered")} value={nf(c.registered)} />
        <Fact icon={<FileText />} label={t("cov.applicants")} value={nf(c.applicants)} strong />
      </dl>
      <Button
        variant="ghost"
        size="sm"
        className="mt-3 w-full text-muted-foreground"
        aria-expanded={active}
        aria-controls="cov-detail"
        onClick={onToggle}
      >
        {active ? t("cov.hideDetails") : t("cov.details")}
        <ChevronDown className={cn("transition-transform", active && "rotate-180")} />
      </Button>
    </div>
  );
}

function Fact({
  icon,
  label,
  value,
  title,
  strong,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  title?: string;
  strong?: boolean;
}) {
  return (
    <div className="flex items-center justify-between gap-2" title={title}>
      {/* Kesilmaydi, ko'chadi: tor kartada "Ro'yxatdan o'tgan" kesilib
          ma'nosi yo'qolardi (ruscha bitta uzun so'z ham sig'sin). */}
      <dt className="flex min-w-0 items-center gap-1.5 text-muted-foreground [&_svg]:size-3.5 [&_svg]:shrink-0">
        {icon}
        <span className="min-w-0 leading-tight [overflow-wrap:anywhere]">{label}</span>
      </dt>
      <dd className={cn("tabular-nums font-semibold", strong && "text-primary")}>{value}</dd>
    </div>
  );
}

/** Qamrov halqasi. Yoy 0 dan qiymatgacha bir marta chiziladi (harakat
 *  kamaytirilgan bo'lsa — darhol). 100% dan oshsa (eskirgan reestr) yoy to'la. */
function Ring({ value, label }: { value: number | null; label: string }) {
  const { t } = useTranslation();
  const r = 40;
  const len = 2 * Math.PI * r;
  const [drawn, setDrawn] = useState(0);
  useEffect(() => {
    const id = requestAnimationFrame(() => setDrawn(Math.min(value ?? 0, 100)));
    return () => cancelAnimationFrame(id);
  }, [value]);
  return (
    <div
      role="img"
      aria-label={`${t("cov.coverage")}: ${label}`}
      className="relative my-4 grid size-24 place-items-center self-center sm:size-28"
    >
      <svg viewBox="0 0 96 96" className="absolute inset-0 -rotate-90" aria-hidden="true">
        <circle cx="48" cy="48" r={r} fill="none" stroke="var(--secondary)" strokeWidth="7" />
        {!!value && (
          <circle
            cx="48"
            cy="48"
            r={r}
            fill="none"
            stroke="var(--primary)"
            strokeWidth="7"
            strokeLinecap="round"
            strokeDasharray={len}
            strokeDashoffset={len * (1 - drawn / 100)}
            className="transition-[stroke-dashoffset] duration-700 ease-out motion-reduce:transition-none"
          />
        )}
      </svg>
      <div className="text-center leading-none">
        <div className="text-xl font-semibold tabular-nums">{label}</div>
        <div className="mt-1 text-[10px] font-medium uppercase tracking-wide text-muted-foreground">
          {t("cov.coverage")}
        </div>
      </div>
    </div>
  );
}

function ProgrammeTable({ c, nf }: { c: CourseCoverage; nf: (n: number) => string }) {
  const { t } = useTranslation();
  const num = "text-right tabular-nums";
  return (
    <Table>
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          <TableHead>{t("cov.colProgramme")}</TableHead>
          <TableHead className="text-right">{t("cov.registered")}</TableHead>
          <TableHead className="text-right">{t("cov.applicants")}</TableHead>
          {TYPES.map((k) => (
            <TableHead key={k} className="text-right">
              {t(`requests.type_${k}`)}
            </TableHead>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {c.programmes.map((p) => (
          <TableRow key={p.program_id}>
            <TableCell className="max-w-[28rem] whitespace-normal">{p.label}</TableCell>
            <TableCell className={num}>{nf(p.registered)}</TableCell>
            <TableCell className={cn(num, "font-semibold", p.applicants > 0 && "text-primary")}>
              {nf(p.applicants)}
            </TableCell>
            {TYPES.map((k) => (
              <TableCell key={k} className={cn(num, !p.by_type[k] && "text-muted-foreground/60")}>
                {nf(p.by_type[k] ?? 0)}
              </TableCell>
            ))}
          </TableRow>
        ))}
        <TableRow className="bg-muted/50 font-semibold hover:bg-muted/50">
          <TableCell>{t("cov.total")}</TableCell>
          <TableCell className={num}>{nf(c.registered)}</TableCell>
          <TableCell className={num}>{nf(c.applicants)}</TableCell>
          {TYPES.map((k) => (
            <TableCell key={k} className={num}>
              {nf(c.by_type[k] ?? 0)}
            </TableCell>
          ))}
        </TableRow>
      </TableBody>
    </Table>
  );
}

/** AI xulosa — faqat bosilganda (har bosish tashqi AI chaqiruvi va jurnal yozuvi). */
function Insight({ year }: { year: number }) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [data, setData] = useState<CoverageInsight | null>(null);

  const run = async () => {
    setBusy(true);
    setErr("");
    try {
      setData(await api.requestsInsight(year));
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const max = Math.max(1, ...(data?.themes ?? []).map((x) => x.count));
  return (
    <Card>
      <CardHeader className="border-b">
        <CardTitle className="flex items-center gap-1.5">
          <Sparkles className="size-4 text-primary" aria-hidden="true" />
          {t("cov.aiTitle")}
        </CardTitle>
        <CardDescription className="max-w-[68ch]">{t("cov.aiDesc")}</CardDescription>
        <CardAction>
          <Button onClick={run} disabled={busy}>
            <Sparkles />
            {data ? t("cov.aiRerun") : t("cov.aiRun")}
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent aria-live="polite">
        {err ? (
          <Alert variant="warning">
            <TriangleAlert />
            <AlertDescription>{err}</AlertDescription>
          </Alert>
        ) : busy ? (
          <div className="space-y-2.5 py-2">
            <p className="text-sm text-muted-foreground">{t("cov.aiLoading")}</p>
            <Skeleton className="h-4 w-11/12" />
            <Skeleton className="h-4 w-4/5" />
            <Skeleton className="h-4 w-2/3" />
          </div>
        ) : !data ? (
          <p className="py-6 text-center text-sm text-muted-foreground">{t("cov.aiIdle")}</p>
        ) : !data.sample_size ? (
          <p className="py-6 text-center text-sm text-muted-foreground">{t("cov.aiEmpty")}</p>
        ) : (
          <div className="space-y-4">
            <div className="grid gap-6 lg:grid-cols-5">
              <div className="space-y-4 lg:col-span-3">
                {data.summary && (
                  <div>
                    <h4 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                      {t("cov.aiSummary")}
                    </h4>
                    <p className="mt-1.5 max-w-[68ch] text-sm leading-relaxed">{data.summary}</p>
                  </div>
                )}
                {data.recommendations.length > 0 && (
                  <div>
                    <h4 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                      {t("cov.aiRecs")}
                    </h4>
                    <ol className="mt-1.5 max-w-[68ch] list-decimal space-y-1 pl-5 text-sm leading-relaxed marker:text-muted-foreground">
                      {data.recommendations.map((r, i) => (
                        <li key={i}>{r}</li>
                      ))}
                    </ol>
                  </div>
                )}
              </div>
              {data.themes.length > 0 && (
                <div className="lg:col-span-2">
                  <h4 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                    {t("cov.aiThemes")}
                  </h4>
                  <ul className="mt-2 space-y-2.5">
                    {data.themes.map((th) => (
                      <li key={th.title}>
                        <div className="flex items-baseline justify-between gap-3 text-[13px]">
                          <span className="min-w-0">{th.title}</span>
                          <span className="shrink-0 tabular-nums text-muted-foreground">{th.count}</span>
                        </div>
                        <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-secondary" aria-hidden="true">
                          <div className="h-full rounded-full bg-primary" style={{ width: `${(th.count / max) * 100}%` }} />
                        </div>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
            <p className="border-t pt-3 text-[11px] text-muted-foreground">
              {t("cov.aiSample", { count: data.sample_size })}
            </p>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
