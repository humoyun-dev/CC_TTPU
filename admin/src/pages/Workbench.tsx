import { useState } from "react";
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
  RefreshCw,
  TriangleAlert,
  Users,
} from "lucide-react";
import { api, type ReportPayload } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { PageHeader } from "@/components/AppShell";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Empty } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { InfoTip } from "@/components/ui/tooltip";
import {
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import { cn, localIsoDate } from "@/lib/utils";
import { RequestsCoverage } from "@/components/RequestsCoverage";
import { CourseOverview } from "@/components/CourseOverview";

/**
 * Bosh sahifa — koordinator va rahbar uchun YAGONA panel.
 *
 * Ilgari bu "ish joyi" edi: beshta bir xil blok, har birida son va
 * "Ochish" tugmasi. U bugungi ishni ko'rsatardi, lekin "jarayon qanday
 * ketyapti?" degan savolga javob bermasdi — buning uchun hisobotlar
 * sahifasiga o'tib, har kesimni qo'lda tanlash kerak edi.
 *
 * Endi bosh sahifa FAQAT ANALITIKA (egasi, 2026-10-05): kirgan zahoti
 * sakkizta navbat va o'nlab "amal qiling" havolasi kutib olardi. Ochiq
 * ishlar SONI endi yon ustunda o'z bo'limi yonida (`useNavItems`), ish
 * esa o'sha bo'lim sahifasida bajariladi.
 *
 *   1. ARIZALAR QAMROVI — "So'rovnoma tahlili" namunasi tartibida: jami
 *      talabalar, ariza berganlar, qamrov; kurslar va yo'nalishlar kesimi;
 *      AI xulosa (`RequestsCoverage`, o'quv yili bo'yicha);
 *   2. O'LCHOVLAR — davr bo'yicha asosiy sonlar va OLDINGI teng davrga
 *      nisbatan o'zgarish (delta HAQIQIY: ikkinchi so'rov bilan olinadi);
 *   3. DIAGRAMMALAR — voronka, arizalar holati, yo'nalish kesimi. Kurs
 *      kesimi diagrammasi olib tashlandi: kurslar kartalari uni takrorlardi.
 *
 * Har bo'lim RUXSAT bilan qo'riqlanadi: koordinatorda `AUDIT_READ` yo'q
 * (tizim holati ko'rinmaydi). Bo'lim yashirinadi, xato chiqmaydi.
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
  return localIsoDate(d);
}

/**
 * Joriy va OLDINGI teng davr — delta shu ikkisidan hisoblanadi.
 *
 * Ikkalasi ham ROPPA-ROSA `days` kun: backend `date_to` ni KIRITADI, ya'ni
 * ilgari "7 kun" sakkiz kunni qamrardi (bugun − 7 … bugun). Oraliq har
 * so'rovda QAYTA hisoblanadi: tab tun bo'yi ochiq qolsa ham "Yangilash"
 * kechagi oynani so'ramaydi.
 */
function windows(days: number | null): {
  cur: Record<string, string>;
  prev: Record<string, string> | null;
} {
  if (days === null) return { cur: {}, prev: null };
  const ago = (n: number) => {
    const d = new Date();
    d.setDate(d.getDate() - n);
    return iso(d);
  };
  return {
    cur: { date_from: ago(days - 1), date_to: ago(0) },
    prev: { date_from: ago(2 * days - 1), date_to: ago(days) },
  };
}

function num(v: unknown): number {
  return typeof v === "number" ? v : 0;
}

export function Workbench() {
  const { t } = useTranslation();
  const { me } = useAuth();
  const perms = me?.permissions ?? [];
  const canReport = perms.includes("REPORT_READ");
  const canAudit = perms.includes("AUDIT_READ");

  const [period, setPeriod] = useState("30");
  const days = PERIODS.find((p) => p.key === period)?.days ?? null;
  // Bosh sahifadagi "Yangilash" qamrov bo'limini ham yangilasin.
  const [refresh, setRefresh] = useState(0);

  // Har so'rov O'Z ruxsatiga bog'langan: ruxsat bo'lmasa umuman
  // yuborilmaydi (bo'sh javob qaytadi), ya'ni panel 403 ko'rsatmaydi.
  const funnel = useApi(
    () => (canReport ? api.report("funnel", windows(days).cur) : Promise.resolve(null)),
    [canReport, period],
  );
  const counts = useApi(
    () => (canReport ? api.report("unique-counts", windows(days).cur) : Promise.resolve(null)),
    [canReport, period],
  );
  const countsPrev = useApi(
    () => {
      const prev = windows(days).prev;
      return canReport && prev ? api.report("unique-counts", prev) : Promise.resolve(null);
    },
    [canReport, period],
  );
  const requests = useApi(
    () => (canReport ? api.report("requests", windows(days).cur) : Promise.resolve(null)),
    [canReport, period],
  );
  const students = useApi(
    () =>
      canReport
        ? api.report("students", { group_by: "program" })
        : Promise.resolve(null),
    [canReport],
  );
  const health = useApi(
    () => (canAudit ? api.opsHealth() : Promise.resolve(null)),
    [canAudit],
  );

  const reloadAll = () => {
    setRefresh((n) => n + 1);
    funnel.reload();
    counts.reload();
    countsPrev.reload();
    requests.reload();
    students.reload();
    health.reload();
  };

  if (!canReport && !canAudit) {
    return (
      <div className="space-y-4">
        <PageHeader title={t("dash.title")} />
        <Empty icon={<ClipboardList />} title={t("dash.noSections")} />
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <PageHeader
        title={t("dash.title")}
        subtitle={t("dash.subtitle")}
        actions={
          <Button
            variant="outline"
            size="icon"
            onClick={reloadAll}
            aria-label={t("common.refresh")}
          >
            <RefreshCw />
          </Button>
        }
      />

      {canReport && <CourseOverview refresh={refresh} />}

      {canReport && <RequestsCoverage refresh={refresh} />}

      {canReport && (
        // Davr tanlovi FAQAT shu bo'limga ta'sir qiladi — shuning uchun u
        // sahifa sarlavhasida emas, bo'lim sarlavhasida turadi. Kesimlar
        // (yo'nalish, kurs) davrga bog'liq emas.
        <section aria-labelledby="dash-process" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="dash-process" className="text-sm font-semibold">
              {t("dash.process")}
            </h2>
            <Tabs value={period} onValueChange={setPeriod}>
              <TabsList>
                {PERIODS.map((p) => (
                  <TabsTrigger key={p.key} value={p.key}>
                    {t(`dash.period_${p.key}`)}
                  </TabsTrigger>
                ))}
              </TabsList>
            </Tabs>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <Metric
              icon={<Users />}
              label={t("dash.kpiCandidacies")}
              value={counts.data ? num(counts.data.candidacies) : undefined}
              prev={countsPrev.data ? num(countsPrev.data.candidacies) : undefined}
              loading={counts.loading && !counts.data}
              hint={counts.error ? t("dash.loadFailed") : t("dash.kpiCandidaciesHint")}
            />
            <Metric
              icon={<Briefcase />}
              label={t("dash.kpiShared")}
              value={
                funnel.data
                  ? (funnel.data.stages?.find((s) => s.stage === "SHARED")?.count ?? 0)
                  : undefined
              }
              loading={funnel.loading && !funnel.data}
              hint={funnel.error ? t("dash.loadFailed") : t("dash.kpiSharedHint")}
            />
            <Metric
              icon={<CheckCircle2 />}
              label={t("dash.kpiStarted")}
              value={counts.data ? num(counts.data.start_events) : undefined}
              prev={countsPrev.data ? num(countsPrev.data.start_events) : undefined}
              loading={counts.loading && !counts.data}
              // Ma'lumot YO'Q bo'lsa ton neytral: xato "hammasi joyida"
              // (yashil) bo'lib ko'rinmasin.
              tone={counts.data ? "ok" : "default"}
              hint={counts.error ? t("dash.loadFailed") : t("dash.kpiStartedHint")}
            />
          </div>
          <div className="grid gap-4 lg:grid-cols-3">
            <FunnelChart q={funnel} />
            <RequestsChart q={requests} />
          </div>
        </section>
      )}

      {/* Davrga bog'liq EMAS kesimlar — bo'lim tashqarisida. */}
      {canReport && <ProgrammeChart q={students} />}
      {canAudit && (
        <div className="grid gap-4 lg:grid-cols-3">
          <HealthStrip q={health} />
        </div>
      )}
    </div>
  );
}

/** Bo'lim so'rovi — `useApi` natijasi. */
type Q<T> = { data: T | null; loading: boolean; error: string; reload: () => void };

/** Skeleton FAQAT birinchi yuklashda: yangilashda eski ma'lumot turadi,
 *  aks holda har "Yangilash" butun ekranni bo'sh qutilarga aylantirardi. */
const firstLoad = (q: Q<unknown>) => q.loading && !q.data;

/**
 * Bo'lim YUKLANMADI — "ma'lumot yo'q" EMAS.
 *
 * Ilgari xato bo'sh natija bilan bir xil chizilardi: diagramma "bu
 * oraliqda ma'lumot yo'q" derdi, navbat umuman yo'qolardi. Koordinator
 * server ishlamay qolganini tinch kun deb o'qirdi.
 */
function SectionError({ error, onRetry }: { error: string; onRetry: () => void }) {
  const { t } = useTranslation();
  return (
    <Alert variant="warning">
      <TriangleAlert />
      <AlertTitle>{t("dash.loadFailed")}</AlertTitle>
      <AlertDescription>
        {/* `useApi` endi har doim o'qiladigan matn beradi (`errorText`). */}
        <p>{error || t("dash.loadFailedHint")}</p>
        <Button variant="outline" size="sm" className="mt-1" onClick={onRetry}>
          <RefreshCw />
          {t("dash.retry")}
        </Button>
      </AlertDescription>
    </Alert>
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

function FunnelChart({ q }: { q: Q<ReportPayload> }) {
  const { t } = useTranslation();
  const data = q.data;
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
        {q.error ? (
          <SectionError error={q.error} onRetry={q.reload} />
        ) : firstLoad(q) ? (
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
                tick={<WrapTick max={18} />}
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

/**
 * Rang HOLATGA bog'langan, tartib raqamiga emas: ilgari davr o'zgarsa bir
 * holat boshqa rangga sakrardi. To'q sariq (signal) yo'q — u faqat "hozir
 * amal qiling". Har rang oq fonda kamida 3:1 (WCAG 1.4.11).
 */
const REQUEST_COLORS: Record<string, string> = {
  DRAFT: "var(--brand-300)",
  SUBMITTED: "var(--brand-600)",
  IN_REVIEW: "var(--brand-400)",
  NEEDS_INFO: "var(--warning)",
  ELIGIBLE_POOL: "var(--success)",
  CLOSED: "var(--muted-foreground)",
};

function RequestsChart({ q }: { q: Q<ReportPayload> }) {
  const { t } = useTranslation();
  const by = (q.data?.by_status ?? {}) as Record<string, number>;
  const rows = Object.entries(by).map(([k, v]) => ({
    key: k,
    label: t(`requests.status_${k}`, { defaultValue: k }),
    value: v,
    fill: REQUEST_COLORS[k] ?? "var(--brand-500)",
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
        {q.error ? (
          <SectionError error={q.error} onRetry={q.reload} />
        ) : firstLoad(q) ? (
          <Skeleton className="h-56 w-full" />
        ) : !total ? (
          <Empty title={t("dash.noData")} className="border-0 py-10" />
        ) : (
          <ChartContainer config={config} className="aspect-auto h-56 w-full animate-page-in">
            <PieChart>
              <ChartTooltip content={<ChartTooltipContent hideLabel />} />
              {/* Halqa (donut): ulushlar; aniq son — sichqoncha izohida. */}
              <Pie
                data={rows}
                dataKey="value"
                nameKey="key"
                // Foizda: tarjima qilingan legenda (ru/en uzunroq) ikki qatorga
                // o'tsa ham halqa qolgan joyga sig'adi, tepasi kesilmaydi.
                innerRadius="58%"
                outerRadius="86%"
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

function ProgrammeChart({ q }: { q: Q<ReportPayload> }) {
  const { t } = useTranslation();
  const data = q.data;
  const config: ChartConfig = {
    employed_confirmed: { label: t("dash.confirmed"), color: "var(--success)" },
    employed_self_reported: { label: t("dash.selfReported"), color: "var(--brand-400)" },
    seeking: { label: t("dash.seeking"), color: "var(--brand-300)" },
  };
  const rows = (data?.rows ?? [])
    .map((r) => ({
      label: String(r.label ?? "—"),
      employed_confirmed: num(r.employed_confirmed),
      employed_self_reported: num(r.employed_self_reported),
      seeking: num(r.seeking),
    }))
    // Eng ko'p talabali yo'nalish tepada: uzun ro'yxatda kattasini darhol ko'rish kerak.
    .sort(
      (a, b) =>
        b.employed_confirmed + b.employed_self_reported + b.seeking -
          (a.employed_confirmed + a.employed_self_reported + a.seeking) ||
        a.label.localeCompare(b.label),
    );
  // Har yo'nalish uchun o'z qatori: yo'nalishlar ko'paysa grafik PASTGA o'sadi, ekranga
  // sig'dirib siqilmaydi (X o'qida 25+ nom bir-birining ustiga chiqib ketgan edi, 2026-10-15).
  const height = Math.max(240, rows.length * 34 + 72);
  const empty =
    !rows.length ||
    rows.every(
      (r) => r.employed_confirmed + r.employed_self_reported + r.seeking === 0,
    );

  return (
    <Card>
      <CardHeader className="border-b">
        <CardTitle className="flex items-center gap-1.5">
          {t("dash.byProgramme")}
          {/* Manba ajratmasi MUHIM: "markaz tasdiqlagan" va "talaba
              o'zi aytgan" bandlik bir xil emas (reja §12). */}
          {data?.source_split && <InfoTip>{data.source_split}</InfoTip>}
        </CardTitle>
      </CardHeader>
      <CardContent>
        {q.error ? (
          <SectionError error={q.error} onRetry={q.reload} />
        ) : firstLoad(q) ? (
          <Skeleton className="h-56 w-full" />
        ) : empty ? (
          <Empty title={t("dash.noData")} className="border-0 py-10" />
        ) : (
          <ChartContainer
            config={config}
            className="aspect-auto w-full animate-page-in"
            style={{ height }}
          >
            {/* Gorizontal ustunlar: nomlar chapda, to'liq kenglikda (uzun yo'nalish
                nomlari X o'qida sig'masdi). */}
            <BarChart
              data={rows}
              layout="vertical"
              margin={{ left: 0, right: 16, top: 4, bottom: 4 }}
            >
              <CartesianGrid horizontal={false} strokeDasharray="3 3" />
              <XAxis
                type="number"
                domain={[0, "dataMax"]}
                tickLine={false}
                axisLine={false}
                allowDecimals={false}
              />
              <YAxis
                dataKey="label"
                type="category"
                width={216}
                tickLine={false}
                axisLine={false}
                interval={0}
                tick={<WrapTick max={32} />}
              />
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
                radius={[0, 4, 4, 0]}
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

/**
 * O'q yorlig'i — birinchi so'z bir qatorda, qolgani ikkinchisida.
 *
 * Recharts matn kengligini noto'g'ri baholaydi: tor ustunda "Bitirgan" va
 * "Kurs noma'lum" bir-birining ustiga chiqardi, voronkada esa ruscha
 * "Отправлено компании" chapdan kesilardi. To'liq nom tooltip'da turadi,
 * shuning uchun uzun qator qisqartiriladi. `textAnchor` ni recharts beradi:
 * `end` — Y o'qi (qatorlar vertikal markazlanadi), `middle` — X o'qi.
 */
function WrapTick({
  x = 0,
  y = 0,
  payload,
  textAnchor = "middle",
  max = 14,
}: {
  x?: number;
  y?: number;
  payload?: { value?: unknown };
  textAnchor?: "start" | "middle" | "end";
  max?: number;
}) {
  const text = String(payload?.value ?? "");
  // Sig'sa — bitta qator; sig'masa o'rtaga eng yaqin bo'shliqdan ikkiga
  // ("Ish taklifi / berildi", "Korxonaga / yuborildi").
  let lines = [text];
  if (text.length > max) {
    const spaces = [...text.matchAll(/ /g)].map((m) => m.index ?? 0);
    if (spaces.length) {
      const cut = spaces.reduce((a, b) =>
        Math.abs(b - text.length / 2) < Math.abs(a - text.length / 2) ? b : a,
      );
      lines = [text.slice(0, cut), text.slice(cut + 1)];
    }
  }
  lines = lines.map((l) => (l.length > max ? `${l.slice(0, max - 1)}…` : l));
  // Y o'qida yorliq ustun o'rtasiga: bitta qator +4, ikki qator -3 dan boshlanadi.
  const first = textAnchor === "end" ? (lines.length > 1 ? -3 : 4) : 12;
  return (
    <text x={x} y={y} textAnchor={textAnchor}>
      {lines.map((l, i) => (
        <tspan key={i} x={x} dy={i === 0 ? first : 14}>
          {l}
        </tspan>
      ))}
    </text>
  );
}

function HealthStrip({
  q,
}: {
  q: Q<{ needs_attention: number; outbox: { by_status: Record<string, number> } }>;
}) {
  const { t } = useTranslation();
  const data = q.data;
  return (
    <Card>
      <CardHeader className="border-b">
        <CardTitle>{t("dash.health")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {q.error ? (
          <SectionError error={q.error} onRetry={q.reload} />
        ) : firstLoad(q) ? (
          <Skeleton className="h-20 w-full" />
        ) : (
          <>
            <div className="flex items-center gap-2.5">
              <span
                className={cn(
                  "size-2.5 shrink-0 rounded-sm",
                  // Ogohlantirish xato emas (DESIGN: Warning Is Not Error).
                  data?.needs_attention ? "bg-warning" : "bg-success",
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
                  {t(`ops.outbox_${k}`, { defaultValue: k })}: {v}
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
