import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  Bar,
  BarChart,
  Cell,
  LabelList,
  Pie,
  PieChart,
  XAxis,
  YAxis,
  CartesianGrid,
} from "recharts";
import {
  ArrowDownRight,
  ArrowRight,
  ArrowUpRight,
  Briefcase,
  CheckCircle2,
  ClipboardList,
  Inbox,
  RefreshCw,
  TriangleAlert,
  Users,
} from "lucide-react";
import { api, ApiError, type ReportPayload, type WorkbenchItem } from "@/lib/api";
import { courseLabel } from "@/lib/course";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { PageHeader } from "@/components/AppShell";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Empty } from "@/components/ui/empty";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { InfoTip } from "@/components/ui/tooltip";
import { toast } from "@/components/ui/sonner";
import {
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import { cn } from "@/lib/utils";

/**
 * Bosh sahifa — koordinator va rahbar uchun YAGONA panel.
 *
 * Ilgari bu "ish joyi" edi: beshta bir xil blok, har birida son va
 * "Ochish" tugmasi. U bugungi ishni ko'rsatardi, lekin "jarayon qanday
 * ketyapti?" degan savolga javob bermasdi — buning uchun hisobotlar
 * sahifasiga o'tib, har kesimni qo'lda tanlash kerak edi.
 *
 * Endi bitta ekranda uch qatlam:
 *   1. O'LCHOVLAR — davr bo'yicha asosiy sonlar va OLDINGI teng davrga
 *      nisbatan o'zgarish (delta HAQIQIY: ikkinchi so'rov bilan olinadi,
 *      taxmin qilinmaydi);
 *   2. DIAGRAMMALAR — voronka, arizalar holati, yo'nalishlar kesimi;
 *   3. NAVBATLAR — aynan shu odam bajarishi kerak bo'lgan ish.
 *
 * Har bo'lim RUXSAT bilan qo'riqlanadi: rahbarda `REQUEST_REVIEW` yo'q
 * (navbat ko'rinmaydi), koordinatorda `AUDIT_READ` yo'q (tizim holati
 * ko'rinmaydi). Bo'lim yashirinadi, xato chiqmaydi.
 */

/** Davr tanlovi — kunlarda. `null` = butun davr (sana filtrisiz). */
const PERIODS = [
  { key: "7", days: 7 },
  { key: "30", days: 30 },
  { key: "90", days: 90 },
  { key: "all", days: null as number | null },
];

/** Nomzodlik YO'LI (chiqish holatlari bu yerga kirmaydi — ular bosqich emas). */
const FLOW = ["INVITED", "CONSENTED", "SHARED", "INTERVIEW", "OFFERED", "STARTED"] as const;

function iso(d: Date) {
  return d.toISOString().slice(0, 10);
}

/** Joriy va OLDINGI teng davr oralig'i — delta shu ikkisidan hisoblanadi. */
function windows(days: number | null): {
  cur: Record<string, string>;
  prev: Record<string, string> | null;
} {
  if (days === null) return { cur: {}, prev: null };
  const today = new Date();
  const from = new Date(today.getTime() - days * 864e5);
  const prevTo = new Date(from.getTime() - 864e5);
  const prevFrom = new Date(prevTo.getTime() - days * 864e5);
  return {
    cur: { date_from: iso(from), date_to: iso(today) },
    prev: { date_from: iso(prevFrom), date_to: iso(prevTo) },
  };
}

function num(v: unknown): number {
  return typeof v === "number" ? v : 0;
}

export function Workbench() {
  const { t } = useTranslation();
  const { me } = useAuth();
  const perms = me?.permissions ?? [];
  const canQueue = perms.includes("REQUEST_REVIEW");
  const canReport = perms.includes("REPORT_READ");
  const canAudit = perms.includes("AUDIT_READ");

  const [period, setPeriod] = useState("30");
  const days = PERIODS.find((p) => p.key === period)?.days ?? null;
  const { cur, prev } = useMemo(() => windows(days), [days]);

  // Har so'rov O'Z ruxsatiga bog'langan: ruxsat bo'lmasa umuman
  // yuborilmaydi (bo'sh javob qaytadi), ya'ni panel 403 ko'rsatmaydi.
  const wb = useApi(
    () => (canQueue ? api.workbench() : Promise.resolve(null)),
    [canQueue],
  );
  const funnel = useApi(
    () => (canReport ? api.report("funnel", cur) : Promise.resolve(null)),
    [canReport, period],
  );
  const counts = useApi(
    () => (canReport ? api.report("unique-counts", cur) : Promise.resolve(null)),
    [canReport, period],
  );
  const countsPrev = useApi(
    () =>
      canReport && prev ? api.report("unique-counts", prev) : Promise.resolve(null),
    [canReport, period],
  );
  const requests = useApi(
    () => (canReport ? api.report("requests", cur) : Promise.resolve(null)),
    [canReport, period],
  );
  const students = useApi(
    () =>
      canReport
        ? api.report("students", { group_by: "program" })
        : Promise.resolve(null),
    [canReport],
  );
  // Kurslar bo'yicha (0023): kurs serverda HISOBLANADI — har 1-sentabrda o'zi oshadi.
  const byCourse = useApi(
    () =>
      canReport
        ? api.report("students", { group_by: "course_year" })
        : Promise.resolve(null),
    [canReport],
  );
  const health = useApi(
    () => (canAudit ? api.opsHealth() : Promise.resolve(null)),
    [canAudit],
  );

  const reloadAll = () => {
    wb.reload();
    funnel.reload();
    counts.reload();
    countsPrev.reload();
    requests.reload();
    students.reload();
    health.reload();
  };

  if (!canQueue && !canReport && !canAudit) {
    return (
      <div className="space-y-4">
        <PageHeader title={t("dash.title")} />
        <Empty icon={<ClipboardList />} title={t("dash.noSections")} />
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title={t("dash.title")}
        subtitle={t("dash.subtitle")}
        actions={
          <div className="flex items-center gap-2">
            {canReport && (
              <Tabs value={period} onValueChange={setPeriod}>
                <TabsList>
                  {PERIODS.map((p) => (
                    <TabsTrigger key={p.key} value={p.key}>
                      {t(`dash.period_${p.key}`)}
                    </TabsTrigger>
                  ))}
                </TabsList>
              </Tabs>
            )}
            <Button variant="outline" size="icon" onClick={reloadAll} aria-label="refresh">
              <RefreshCw />
            </Button>
          </div>
        }
      />

      {/* ── 1-qatlam: o'lchovlar ─────────────────────────────────────── */}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {canQueue && (
          <Metric
            icon={<TriangleAlert />}
            label={t("dash.kpiAttention")}
            value={wb.data?.e_tibor}
            loading={wb.loading}
            tone={wb.data && wb.data.e_tibor > 0 ? "signal" : "ok"}
            hint={
              wb.data?.e_tibor === 0
                ? t("workbench.allClear")
                : t("workbench.subtitle")
            }
          />
        )}
        {canReport && (
          <>
            <Metric
              icon={<Users />}
              label={t("dash.kpiCandidacies")}
              value={num(counts.data?.candidacies)}
              prev={countsPrev.data ? num(countsPrev.data.candidacies) : undefined}
              loading={counts.loading}
              hint={t("dash.kpiCandidaciesHint")}
            />
            <Metric
              icon={<Briefcase />}
              label={t("dash.kpiShared")}
              value={
                funnel.data?.stages?.find((s) => s.stage === "SHARED")?.count ?? 0
              }
              loading={funnel.loading}
              hint={t("dash.kpiSharedHint")}
            />
            <Metric
              icon={<CheckCircle2 />}
              label={t("dash.kpiStarted")}
              value={num(counts.data?.start_events)}
              prev={countsPrev.data ? num(countsPrev.data.start_events) : undefined}
              loading={counts.loading}
              tone="ok"
              hint={t("dash.kpiStartedHint")}
            />
          </>
        )}
      </div>

      {/* ── 2-qatlam: diagrammalar ───────────────────────────────────── */}
      {canReport && (
        <div className="grid gap-4 lg:grid-cols-3">
          <FunnelChart data={funnel.data} loading={funnel.loading} />
          <RequestsChart data={requests.data} loading={requests.loading} />
        </div>
      )}

      {/* ── 3-qatlam: navbatlar ──────────────────────────────────────── */}
      {canQueue && <Queues wb={wb} />}

      {/* ── 4-qatlam: ikkinchi darajali kesimlar ─────────────────────── */}
      {canReport && (
        <div className="grid gap-4 lg:grid-cols-3">
          <ProgrammeChart data={students.data} loading={students.loading} />
          <ProgrammeChart
            data={byCourse.data}
            loading={byCourse.loading}
            title={t("dash.byCourse")}
            tip={t("students.courseRule")}
            narrow
            // Serverdagi yorliq "1".."5"/"—" — ko'rinishi: "1-kurs" … "Bitirgan".
            label={(v) => courseLabel(t, v)}
            // Tartib: 1-kurs → 4-kurs → bitirgan → noma'lum (hajm bo'yicha emas).
            sort={(a, b) => (Number(a) || 99) - (Number(b) || 99)}
          />
        </div>
      )}
      {canAudit && (
        <div className="grid gap-4 lg:grid-cols-3">
          <HealthStrip data={health.data} loading={health.loading} />
        </div>
      )}
    </div>
  );
}

/* ── O'lchov kartasi ─────────────────────────────────────────────────── */

/**
 * Bitta son + KONTEKST.
 *
 * `prev` berilsa oldingi TENG davr bilan farq ko'rsatiladi. Farq
 * hisoblanmaydi — u ikkinchi so'rovdan keladi, ya'ni raqam manbaga
 * bog'langan. Oldingi davr bo'lmasa (butun davr tanlovi) belgi umuman
 * chizilmaydi: "0%" yolg'on o'qilardi.
 */
function Metric({
  icon,
  label,
  value,
  prev,
  hint,
  tone = "default",
  loading,
}: {
  icon: React.ReactNode;
  label: string;
  value?: number;
  prev?: number;
  hint?: string;
  tone?: "default" | "ok" | "signal";
  loading?: boolean;
}) {
  const delta = prev === undefined || value === undefined ? null : value - prev;
  const up = (delta ?? 0) > 0;
  return (
    <Card className="gap-2 py-3.5">
      <CardContent className="space-y-1.5">
        <div className="flex items-center gap-2 text-muted-foreground">
          <span
            className={cn(
              "grid size-7 shrink-0 place-items-center rounded-md [&_svg]:size-3.5",
              tone === "signal" && "bg-signal/10 text-signal",
              tone === "ok" && "bg-success/10 text-success",
              tone === "default" && "bg-muted text-muted-foreground",
            )}
          >
            {icon}
          </span>
          <span className="truncate text-xs font-medium">{label}</span>
        </div>
        {loading ? (
          <Skeleton className="h-8 w-16" />
        ) : (
          <div className="flex items-baseline gap-2">
            <span className="text-3xl font-semibold leading-none tabular-nums">
              {value ?? "—"}
            </span>
            {delta !== null && delta !== 0 && (
              <span
                className={cn(
                  "flex items-center gap-0.5 text-xs font-medium tabular-nums",
                  up ? "text-success" : "text-muted-foreground",
                )}
              >
                {up ? <ArrowUpRight className="size-3" /> : <ArrowDownRight className="size-3" />}
                {up ? "+" : ""}
                {delta}
              </span>
            )}
          </div>
        )}
        {hint && <p className="line-clamp-2 text-[11px] text-muted-foreground">{hint}</p>}
      </CardContent>
    </Card>
  );
}

/* ── Voronka ─────────────────────────────────────────────────────────── */

function FunnelChart({ data, loading }: { data: ReportPayload | null; loading: boolean }) {
  const { t } = useTranslation();
  const config: ChartConfig = {
    count: { label: t("dash.candidates"), color: "var(--primary)" },
  };
  const rows =
    data?.stages
      ?.filter((s) => (FLOW as readonly string[]).includes(s.stage))
      .map((s) => ({ stage: t(`candidacy.${s.stage}`), count: s.count })) ?? [];
  const empty = !rows.length || rows.every((r) => r.count === 0);

  return (
    <Card className="lg:col-span-2">
      <CardHeader className="border-b">
        <CardTitle className="flex items-center gap-1.5">
          {t("dash.funnel")}
          {data?.denominator && <InfoTip>{data.denominator}</InfoTip>}
        </CardTitle>
      </CardHeader>
      <CardContent>
        {loading ? (
          <Skeleton className="h-56 w-full" />
        ) : empty ? (
          <Empty title={t("dash.noData")} className="border-0 py-10" />
        ) : (
          <ChartContainer config={config} className="aspect-auto h-56 w-full animate-page-in">
            {/* Gorizontal ustunlar: bosqich nomlari uzun (uch tilda ham),
                vertikal o'qda ular qiyshaytirilgan holda o'qilmasdi. */}
            <BarChart
              data={rows}
              layout="vertical"
              margin={{ left: 0, right: 24, top: 4, bottom: 4 }}
            >
              <CartesianGrid horizontal={false} strokeDasharray="3 3" />
              {/* Domen ANIQ beriladi: yashirin o'qda Recharts uni
                  ma'lumotdagi boshqa raqamli maydonlardan ham yig'ib
                  yuborishi mumkin. */}
              <XAxis type="number" hide domain={[0, "dataMax"]} />
              <YAxis
                dataKey="stage"
                type="category"
                width={128}
                tickLine={false}
                axisLine={false}
              />
              <ChartTooltip
                cursor={false}
                content={<ChartTooltipContent labelKey="stage" />}
              />
              <Bar
                dataKey="count"
                fill="var(--color-count)"
                radius={[0, 4, 4, 0]}
                barSize={18}
                isAnimationActive={false}
              >
                {/* Qiymat ustun OXIRIDA: sichqonchani olib borish shart
                    emas, son darhol o'qiladi. */}
                <LabelList
                  dataKey="count"
                  position="right"
                  offset={8}
                  className="fill-foreground text-[11px] font-medium"
                />
              </Bar>
            </BarChart>
          </ChartContainer>
        )}
      </CardContent>
    </Card>
  );
}

/* ── Arizalar holati ─────────────────────────────────────────────────── */

const REQUEST_COLORS = [
  "var(--brand-600)",
  "var(--brand-400)",
  "var(--brand-200)",
  "var(--signal)",
  "var(--success)",
];

function RequestsChart({ data, loading }: { data: ReportPayload | null; loading: boolean }) {
  const { t } = useTranslation();
  const by = (data?.by_status ?? {}) as Record<string, number>;
  const rows = Object.entries(by).map(([k, v], i) => ({
    key: k,
    label: t(`requests.status_${k}`, { defaultValue: k }),
    value: v,
    fill: REQUEST_COLORS[i % REQUEST_COLORS.length],
  }));
  const total = rows.reduce((a, r) => a + r.value, 0);
  const config: ChartConfig = Object.fromEntries(
    rows.map((r) => [r.key, { label: r.label, color: r.fill }]),
  );

  return (
    <Card>
      <CardHeader className="border-b">
        <CardTitle>{t("dash.requestsByStatus")}</CardTitle>
      </CardHeader>
      <CardContent>
        {loading ? (
          <Skeleton className="h-56 w-full" />
        ) : !total ? (
          <Empty title={t("dash.noData")} className="border-0 py-10" />
        ) : (
          <ChartContainer config={config} className="aspect-auto h-56 w-full animate-page-in">
            <PieChart>
              <ChartTooltip content={<ChartTooltipContent hideLabel />} />
              {/* Halqa (donut) — o'rtasida JAMI son turadi: ulushlarni
                  ko'rish bilan birga "nechta?" savoliga ham javob. */}
              <Pie
                data={rows}
                dataKey="value"
                nameKey="key"
                innerRadius={52}
                outerRadius={78}
                paddingAngle={2}
                strokeWidth={0}
                isAnimationActive={false}
              >
                {rows.map((r) => (
                  <Cell key={r.key} fill={r.fill} />
                ))}
              </Pie>
              <ChartLegend content={<ChartLegendContent />} />
            </PieChart>
          </ChartContainer>
        )}
      </CardContent>
    </Card>
  );
}

/* ── Yo'nalishlar kesimi ─────────────────────────────────────────────── */

function ProgrammeChart({
  data,
  loading,
  title,
  tip,
  narrow = false,
  label = (v) => v,
  sort,
}: {
  data: ReportPayload | null;
  loading: boolean;
  title?: string;
  tip?: string;
  narrow?: boolean;
  label?: (raw: string) => string;
  sort?: (a: string, b: string) => number;
}) {
  const { t } = useTranslation();
  const config: ChartConfig = {
    employed_confirmed: { label: t("dash.confirmed"), color: "var(--success)" },
    employed_self_reported: { label: t("dash.selfReported"), color: "var(--brand-400)" },
    seeking: { label: t("dash.seeking"), color: "var(--brand-200)" },
  };
  const raw = [...(data?.rows ?? [])];
  if (sort) raw.sort((a, b) => sort(String(a.label ?? "—"), String(b.label ?? "—")));
  const rows = raw.map((r) => ({
    label: label(String(r.label ?? "—")),
    employed_confirmed: num(r.employed_confirmed),
    employed_self_reported: num(r.employed_self_reported),
    seeking: num(r.seeking),
  }));
  const empty =
    !rows.length ||
    rows.every(
      (r) => r.employed_confirmed + r.employed_self_reported + r.seeking === 0,
    );

  return (
    <Card className={narrow ? "lg:col-span-1" : "lg:col-span-2"}>
      <CardHeader className="border-b">
        <CardTitle className="flex items-center gap-1.5">
          {title ?? t("dash.byProgramme")}
          {/* Manba ajratmasi MUHIM: "markaz tasdiqlagan" va "talaba
              o'zi aytgan" bandlik bir xil emas (reja §12). Qo'shimcha izoh
              (masalan kurs qoidasi) — O'SHA bitta belgida, ikkita "?" emas. */}
          {(tip || data?.source_split) && (
            <InfoTip>
              {tip}
              {tip && data?.source_split ? <br /> : null}
              {tip && data?.source_split ? <br /> : null}
              {data?.source_split}
            </InfoTip>
          )}
        </CardTitle>
      </CardHeader>
      <CardContent>
        {loading ? (
          <Skeleton className="h-56 w-full" />
        ) : empty ? (
          <Empty title={t("dash.noData")} className="border-0 py-10" />
        ) : (
          <ChartContainer config={config} className="aspect-auto h-60 w-full animate-page-in">
            <BarChart data={rows} margin={{ left: -16, right: 8, top: 4 }}>
              <CartesianGrid vertical={false} strokeDasharray="3 3" />
              <XAxis
                dataKey="label"
                tickLine={false}
                axisLine={false}
                interval={0}
                height={48}
                tickFormatter={(v: string) => (v.length > 16 ? `${v.slice(0, 15)}…` : v)}
              />
              <YAxis tickLine={false} axisLine={false} allowDecimals={false} width={32} />
              <ChartTooltip content={<ChartTooltipContent labelKey="label" />} />
              {/* Ustun ichida TAXLANGAN: bir yo'nalishning butun tarkibi
                  bitta ustunda ko'rinadi, yonma-yon uchta ustun esa
                  solishtirishni qiyinlashtirardi. */}
              <Bar
                dataKey="employed_confirmed"
                stackId="a"
                fill="var(--color-employed_confirmed)"
                isAnimationActive={false}
              />
              <Bar
                dataKey="employed_self_reported"
                stackId="a"
                fill="var(--color-employed_self_reported)"
                isAnimationActive={false}
              />
              <Bar
                dataKey="seeking"
                stackId="a"
                fill="var(--color-seeking)"
                radius={[4, 4, 0, 0]}
                isAnimationActive={false}
              />
              <ChartLegend content={<ChartLegendContent />} />
            </BarChart>
          </ChartContainer>
        )}
      </CardContent>
    </Card>
  );
}

/* ── Tizim holati ────────────────────────────────────────────────────── */

function HealthStrip({
  data,
  loading,
}: {
  data: { needs_attention: number; outbox: { by_status: Record<string, number> } } | null;
  loading: boolean;
}) {
  const { t } = useTranslation();
  return (
    <Card>
      <CardHeader className="border-b">
        <CardTitle>{t("dash.health")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {loading ? (
          <Skeleton className="h-20 w-full" />
        ) : (
          <>
            <div className="flex items-center gap-2.5">
              <span
                className={cn(
                  "size-2.5 shrink-0 rounded-sm",
                  data?.needs_attention ? "bg-destructive" : "bg-success",
                )}
              />
              <p className="text-sm">
                {data?.needs_attention
                  ? t("ops.needsAttention", { n: data.needs_attention })
                  : t("ops.allClear")}
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {Object.entries(data?.outbox.by_status ?? {}).map(([k, v]) => (
                <Badge key={k}>
                  {k}: {v}
                </Badge>
              ))}
            </div>
            <Button variant="outline" size="sm" asChild>
              <Link to="/ops">
                {t("workbench.open")}
                <ArrowRight />
              </Link>
            </Button>
          </>
        )}
      </CardContent>
    </Card>
  );
}

/* ── Navbatlar ───────────────────────────────────────────────────────── */

type WbApi = ReturnType<typeof useApi<Awaited<ReturnType<typeof api.workbench>> | null>>;

/**
 * Bugungi ish — beshta navbat, bittasi ko'rinadi.
 *
 * Ilgari beshta blok bir vaqtda chizilardi va ekranning yarmi
 * "0 ta, ochish" degan bo'sh kartalar edi. Bo'limlar (tabs) esa
 * sonlarni sarlavhada saqlab qoladi — ya'ni "qayerda ish bor" bir
 * qarashda ko'rinadi — lekin faqat bittasining ichi chiziladi.
 */
function Queues({ wb }: { wb: WbApi }) {
  const { t } = useTranslation();
  const data = wb.data;
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const toggle = (id: string) =>
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));

  const runBulk = (action: "claim" | "due", due_at?: string | null) => async () => {
    setBusy(true);
    try {
      const r = await api.workbenchBulk({ ids: picked, action, due_at });
      // Natija HAR ELEMENT bo'yicha: nechta o'tdi va nechta o'tmadi.
      // Jimgina "bajarildi" deyish yolg'on ishonch berardi.
      const text = t("workbench.bulkResult", {
        ok: r.bajarildi.length,
        fail: r.bajarilmadi.length,
      });
      if (r.bajarilmadi.length) toast.warning(text);
      else toast.success(text);
      setPicked([]);
      wb.reload();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "error");
    } finally {
      setBusy(false);
    }
  };

  if (wb.loading) return <Skeleton className="h-64 w-full" />;
  if (!data) return null;

  const tabs = [
    {
      key: "mine",
      label: t("workbench.myRequests"),
      count: data.arizalarim.jami,
      href: "/requests",
      items: data.arizalarim.elementlar,
      line: (it: WorkbenchItem) => [it.talaba ?? "—", `${it.tur ?? ""} ${it.holat ?? ""}`],
      pickable: true,
    },
    {
      key: "unassigned",
      label: t("workbench.unassigned"),
      count: data.egasiz_navbat.jami,
      href: "/requests",
      items: [] as WorkbenchItem[],
      hint: data.egasiz_navbat.keyingi_qadam,
      line: () => ["", ""],
    },
    {
      key: "followups",
      label: t("workbench.followups"),
      count: data.kuzatuv.jami,
      href: "/followups",
      items: data.kuzatuv.elementlar,
      line: (it: WorkbenchItem) => [it.bosqich ?? "—", ""],
    },
    {
      key: "documents",
      label: t("workbench.documents"),
      count: data.hujjatlar.jami,
      href: "/review",
      items: [] as WorkbenchItem[],
      hint: data.hujjatlar.keyingi_qadam,
      line: () => ["", ""],
    },
    {
      key: "employer",
      label: t("workbench.awaitingEmployer"),
      count: data.korxona_javobi_kutilmoqda.jami,
      href: "/lists",
      items: data.korxona_javobi_kutilmoqda.elementlar,
      hint: t("workbench.silence", { n: data.korxona_javobi_kutilmoqda.kunlar }),
      line: (it: WorkbenchItem) => [
        it.talaba ?? "—",
        `${it.vakansiya ?? "—"} — ${it.korxona ?? "—"}`,
      ],
    },
    {
      key: "companySteps",
      label: t("workbench.companySteps"),
      count: data.korxona_qadamlari.jami,
      href: "/companies",
      items: data.korxona_qadamlari.elementlar,
      hint: t("workbench.companyStepsHint"),
      line: (it: WorkbenchItem) => [it.korxona ?? "—", t("workbench.dueOn", { d: it.muddat })],
    },
    {
      key: "employerFeedback",
      label: t("workbench.employerFeedback"),
      count: data.korxona_fikri.jami,
      href: "/pipeline",
      items: data.korxona_fikri.elementlar,
      line: (it: WorkbenchItem) => [
        `${it.talaba ?? "—"} — ${it.korxona ?? "—"}`,
        `${t(`hiring.decision_${it.qaror}`)}${it.izoh ? `: ${it.izoh}` : ""}`,
      ],
    },
    {
      key: "interviews",
      label: t("workbench.interviews"),
      count: data.suhbatlar.jami,
      href: "/pipeline",
      items: data.suhbatlar.elementlar,
      line: (it: WorkbenchItem) => [
        `${it.talaba ?? "—"} — ${it.korxona ?? "—"}`,
        it.muddat ? new Date(it.muddat).toLocaleString() : "",
      ],
    },
  ];

  // Ochilishda ish BOR navbat tanlanadi: standart "mening arizalarim"
  // bo'sh bo'lsa koordinator bo'sh ekranni ko'rib, qayerda ish borligini
  // qo'lda qidirib yurardi.
  const firstWithWork = tabs.find((x) => x.count > 0)?.key ?? "mine";

  return (
    <Card className="py-0">
      <Tabs defaultValue={firstWithWork}>
        <div className="flex flex-wrap items-center gap-2 border-b px-4 py-3">
          <TabsList className="h-auto flex-wrap">
            {tabs.map((tab) => (
              <TabsTrigger key={tab.key} value={tab.key} className="gap-1.5">
                {tab.label}
                {/* Son SARLAVHADA qoladi: qaysi navbatda ish borligi
                    bo'lim ochilmasdan ham ko'rinishi kerak. */}
                <Badge variant={tab.count > 0 ? "signal" : "default"} className="tabular-nums">
                  {tab.count}
                </Badge>
              </TabsTrigger>
            ))}
          </TabsList>
        </div>

        {tabs.map((tab) => (
          <TabsContent key={tab.key} value={tab.key} className="px-4 pb-4 pt-3">
            {tab.hint && <p className="mb-2 text-[13px] text-muted-foreground">{tab.hint}</p>}

            {tab.items.length === 0 ? (
              <Empty
                icon={<Inbox />}
                title={t("dash.queueEmpty")}
                className="border-0 py-8"
                action={
                  <Button variant="outline" size="sm" asChild>
                    <Link to={tab.href}>
                      {t("workbench.open")}
                      <ArrowRight />
                    </Link>
                  </Button>
                }
              />
            ) : (
              <div className="divide-y rounded-md border">
                {tab.items.map((it, i) => {
                  const [head, sub] = tab.line(it);
                  return (
                    <div
                      key={it.id}
                      style={{ animationDelay: `${Math.min(i, 8) * 22}ms` }}
                      className="flex animate-row-in items-start gap-2.5 px-3 py-2.5 transition-colors hover:bg-muted/60"
                    >
                      {/* Tanlash FAQAT ommaviy amal qo'llanadigan navbatda. */}
                      {tab.pickable && (
                        <Checkbox
                          className="mt-0.5"
                          checked={picked.includes(it.id)}
                          onCheckedChange={() => toggle(it.id)}
                          aria-label={head}
                        />
                      )}
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <span className="truncate text-sm font-medium">{head}</span>
                          {it.kechikkan && (
                            <Badge variant="signal">{t("dash.overdue")}</Badge>
                          )}
                        </div>
                        {sub.trim() && (
                          <p className="truncate text-xs text-muted-foreground">{sub}</p>
                        )}
                        {/* Aynan shu element bo'yicha nima qilish kerak. */}
                        <p className="mt-0.5 text-xs text-primary">{it.keyingi_qadam}</p>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {tab.pickable && picked.length > 0 && (
              <div className="mt-3 flex flex-wrap items-center gap-2 rounded-md border bg-muted px-3 py-2">
                <span className="text-xs text-muted-foreground">
                  {t("workbench.picked", { n: picked.length })}
                </span>
                <Separator orientation="vertical" className="h-5" />
                <Button size="sm" disabled={busy} onClick={runBulk("claim")}>
                  {t("workbench.bulkClaim")}
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={busy}
                  onClick={runBulk("due", new Date(Date.now() + 7 * 864e5).toISOString())}
                >
                  {t("workbench.bulkDueWeek")}
                </Button>
                <Button size="sm" variant="ghost" disabled={busy} onClick={runBulk("due", null)}>
                  {t("workbench.bulkDueClear")}
                </Button>
              </div>
            )}

            {tab.items.length > 0 && (
              <Button variant="ghost" size="sm" className="mt-2" asChild>
                <Link to={tab.href}>
                  {t("workbench.open")}
                  <ArrowRight />
                </Link>
              </Button>
            )}
          </TabsContent>
        ))}
      </Tabs>
    </Card>
  );
}
