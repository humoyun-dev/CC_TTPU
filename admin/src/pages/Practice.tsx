import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  AlertTriangle,
  Building2,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  Download,
  MapPin,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  X,
} from "lucide-react";
import { api, errorText } from "@/lib/api";
import {
  practiceApi,
  PRACTICE_STATUSES,
  type PracticeRow,
  type PracticeStatus,
  type Requirement,
  type RequirementBody,
} from "@/lib/apiPractice";
import { useApi } from "@/lib/useApi";
import { CreditBar } from "@/components/CreditBar";
import { PracticeMap } from "@/components/PracticeMap";
import { useAuth } from "@/lib/auth";
import { fmtDate, fmtDateTime } from "@/lib/utils";
import { PageHeader } from "@/components/AppShell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input, Label } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

const PAGE = 50;
const STATUS_VARIANT = {
  needs_location: "warning",
  active: "brand",
  completed: "success",
  failed: "destructive",
} as const;
const TOOLBAR = "flex min-h-14 flex-wrap items-center gap-2 border-b px-3 py-2";

// soat:daqiqa — bot ("1 soat 35 daq") va sessiyalar jadvali bilan bir xil son; kasrli
// soat (1,5) yaxlitlanib boshqa ekrandagidan farq qilardi. 1199 daq "19:59", "20:00" emas.
const hm = (min: number) => `${Math.floor(min / 60)}:${String(min % 60).padStart(2, "0")}`;

/**
 * Majburiy amaliyot (qaror LO) — kuzatish va norma.
 *
 * Soatni FAQAT tizim yozadi (Telegram jonli joylashuvi, ofisdan 150 m).
 * Shuning uchun bu yerda soat, kompaniya yoki ofis nuqtasini tahrirlash
 * YO'Q — backendda ham bunday endpoint ataylab yaratilmagan.
 */
export function Practice() {
  const { t } = useTranslation();
  return (
    <div className="space-y-4">
      <PageHeader title={t("practice.title")} subtitle={t("practice.subtitle")} />
      <Tabs defaultValue="progress">
        <TabsList>
          <TabsTrigger value="progress">{t("practice.tabProgress")}</TabsTrigger>
          <TabsTrigger value="map">{t("practice.tabMap")}</TabsTrigger>
          <TabsTrigger value="norms">{t("practice.tabNorms")}</TabsTrigger>
          <TabsTrigger value="companies">{t("practice.tabCompanies")}</TabsTrigger>
        </TabsList>
        <TabsContent value="progress" className="mt-4">
          <ProgressTab />
        </TabsContent>
        <TabsContent value="map" className="mt-4">
          <MapTab />
        </TabsContent>
        <TabsContent value="norms" className="mt-4">
          <NormsTab />
        </TabsContent>
        <TabsContent value="companies" className="mt-4">
          <CompaniesTab />
        </TabsContent>
      </Tabs>
    </div>
  );
}

function ProgressTab() {
  const { t, i18n } = useTranslation();
  const [reqId, setReqId] = useState("");
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [open, setOpen] = useState<PracticeRow | null>(null);
  const [busy, setBusy] = useState(false);

  const reqs = useApi(() => practiceApi.requirements(), []);
  // Umumiy sonlar holat filtrisiz — har holatda nechta talaba borligini ko'rsatadi.
  const summary = useApi(() => practiceApi.summary(reqId || undefined), [reqId]);
  const filter = { requirement_id: reqId || undefined, status: status || undefined, q: search || undefined };
  const list = useApi(
    () => practiceApi.students({ ...filter, limit: PAGE, offset: page * PAGE }),
    [reqId, status, search, page],
  );
  const rows = list.data?.items ?? [];
  const filtered = Boolean(reqId || status || search);

  const pick = (set: (v: string) => void) => (v: string) => {
    set(v === "ALL" ? "" : v);
    setPage(0);
  };
  const reset = () => {
    setReqId("");
    setStatus("");
    setQ("");
    setSearch("");
    setPage(0);
  };
  const exportXlsx = async () => {
    setBusy(true);
    try {
      await practiceApi.exportXlsx(filter);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const tiles: { key: "total" | PracticeStatus; label: string }[] = [
    { key: "total", label: t("practice.sum.total") },
    ...(["active", "completed", "needs_location", "failed"] as const).map((k) => ({
      key: k,
      label: t(`practice.status.${k}`),
    })),
  ];

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {tiles.map((x) => (
          <Card key={x.key} className="gap-1 px-4 py-3">
            <p className="text-xs text-muted-foreground">{x.label}</p>
            <p className="text-2xl font-semibold tabular-nums">{summary.data ? summary.data[x.key] : "—"}</p>
          </Card>
        ))}
      </div>

      <Card className="gap-0 overflow-hidden py-0">
        <div className={TOOLBAR}>
          <form
            className="relative w-full sm:w-56"
            onSubmit={(e) => {
              e.preventDefault();
              setSearch(q.trim());
              setPage(0);
            }}
          >
            <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              className="h-8 pl-8"
              value={q}
              maxLength={100}
              onChange={(e) => setQ(e.target.value)}
              placeholder={t("practice.searchHint")}
              aria-label={t("practice.search")}
            />
          </form>
          <SelectField
            size="sm"
            className="w-56"
            value={reqId || "ALL"}
            onValueChange={pick(setReqId)}
            options={[
              { value: "ALL", label: t("practice.allNorms") },
              ...(reqs.data ?? []).map((r) => ({ value: r.id, label: r.title })),
            ]}
          />
          <SelectField
            size="sm"
            className="w-48"
            value={status || "ALL"}
            onValueChange={pick(setStatus)}
            options={[
              { value: "ALL", label: t("practice.allStatuses") },
              ...PRACTICE_STATUSES.map((s) => ({ value: s, label: t(`practice.status.${s}`) })),
            ]}
          />
          {filtered && (
            <Button size="sm" variant="ghost" className="h-8 text-muted-foreground" onClick={reset}>
              <X />
              {t("students.resetFilters")}
            </Button>
          )}
          <Button
            size="sm"
            variant="outline"
            className="ml-auto h-8"
            disabled={busy}
            title={t("practice.exportHint")}
            onClick={exportXlsx}
          >
            <Download />
            {t("practice.export")}
          </Button>
          <Button
            size="icon"
            variant="ghost"
            className="size-8 text-muted-foreground"
            aria-label={t("common.refresh")}
            title={t("common.refresh")}
            onClick={() => {
              void list.reload();
              void summary.reload();
            }}
          >
            <RefreshCw />
          </Button>
        </div>

        <Table>
          <TableHeader className="bg-muted/40">
            <TableRow className="hover:bg-transparent">
              <TableHead>{t("practice.col.student")}</TableHead>
              <TableHead>{t("practice.col.company")}</TableHead>
              <TableHead className="w-60">{t("practice.col.hours")}</TableHead>
              <TableHead>{t("practice.col.status")}</TableHead>
              <TableHead>{t("practice.col.flags")}</TableHead>
              <TableHead className="text-right">{t("practice.col.lastPing")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {list.loading && <SkeletonBody cols={6} />}
            {!list.loading &&
              rows.map((p) => {
                const pct = Math.min(100, Math.round((p.counted_minutes / Math.max(1, p.required_minutes)) * 100));
                const flags = [...new Set([...p.flags, ...p.session_flags])];
                const flagText = flags.map((f) => t(`practice.flag.${f}`)).join("\n");
                return (
                  <TableRow key={p.id} className="cursor-pointer" onClick={() => setOpen(p)}>
                    <TableCell>
                      {/* Tugma — klaviatura bilan ochish uchun; bosish qatorga ko'tariladi. */}
                      <button type="button" className="text-left font-medium hover:underline">
                        {p.student_name}
                      </button>
                      <span className="block text-xs text-muted-foreground">{p.student_id_number}</span>
                    </TableCell>
                    <TableCell className="max-w-56">
                      <span className="block truncate">{p.company_name}</span>
                      <span className="block truncate text-xs text-muted-foreground">
                        {t("practice.stir", { stir: p.company_stir })} · {t(`practice.source.${p.company_source}`)}
                      </span>
                    </TableCell>
                    <TableCell>
                      <span className="mb-1 block text-xs tabular-nums text-muted-foreground">
                        {t("practice.hours", {
                          done: hm(p.counted_minutes),
                          need: hm(p.required_minutes),
                        })}
                      </span>
                      <CreditBar pct={pct} creditsEarned={p.credits_earned} creditsTotal={p.credits_total} />
                    </TableCell>
                    <TableCell>
                      <Badge variant={STATUS_VARIANT[p.status]}>{t(`practice.status.${p.status}`)}</Badge>
                    </TableCell>
                    <TableCell>
                      {flags.length ? (
                        <Badge variant="warning" title={flagText}>
                          <AlertTriangle />
                          <span aria-hidden>{flags.length}</span>
                          <span className="sr-only">{flagText}</span>
                        </Badge>
                      ) : (
                        <span className="text-muted-foreground">—</span>
                      )}
                    </TableCell>
                    <TableCell className="text-right tabular-nums text-muted-foreground">
                      {fmtDateTime(p.last_ping_at, i18n.language) || "—"}
                    </TableCell>
                  </TableRow>
                );
              })}
            {!list.loading && !rows.length && (
              <EmptyRow
                cols={6}
                icon={<MapPin />}
                text={list.error || t(filtered ? "practice.noMatch" : "practice.empty")}
                onReset={filtered ? reset : undefined}
              />
            )}
          </TableBody>
        </Table>
        <Pager page={page} total={list.data?.total ?? 0} loading={list.loading} onPage={setPage} />
      </Card>

      <Dialog open={open !== null} onOpenChange={(v) => !v && setOpen(null)}>
        <DialogContent className="max-w-5xl [&>*]:min-w-0">{open && <Sessions row={open} />}</DialogContent>
      </Dialog>
    </div>
  );
}

function Sessions({ row }: { row: PracticeRow }) {
  const { t, i18n } = useTranslation();
  const { data, loading, error } = useApi(() => practiceApi.sessions(row.id), [row.id]);
  const flags = [...new Set([...row.flags, ...row.session_flags])];
  return (
    <>
      <DialogHeader>
        <DialogTitle>{row.student_name}</DialogTitle>
        <DialogDescription>
          {row.company_name} · {row.requirement_title} ·{" "}
          {t("practice.hours", {
            done: hm(row.counted_minutes),
            need: hm(row.required_minutes),
          })}
        </DialogDescription>
      </DialogHeader>

      <CreditBar
        labels
        pct={Math.min(100, Math.round((row.counted_minutes / Math.max(1, row.required_minutes)) * 100))}
        creditsEarned={row.credits_earned}
        creditsTotal={row.credits_total}
      />

      {flags.length > 0 && (
        <div className="rounded-md border border-warning/30 bg-warning/10 px-3 py-2 text-sm">
          <p className="font-medium">{t("practice.flagsHint")}</p>
          <ul className="mt-1 list-disc pl-5 text-muted-foreground">
            {flags.map((f) => (
              <li key={f}>{t(`practice.flag.${f}`)}</li>
            ))}
          </ul>
        </div>
      )}

      <Table>
        <TableHeader className="bg-muted/40">
          <TableRow className="hover:bg-transparent">
            <TableHead>{t("practice.ses.day")}</TableHead>
            <TableHead>{t("practice.ses.started")}</TableHead>
            <TableHead>{t("practice.ses.ended")}</TableHead>
            <TableHead>{t("practice.ses.reason")}</TableHead>
            <TableHead className="text-right">{t("practice.ses.raw")}</TableHead>
            <TableHead className="text-right">{t("practice.ses.credited")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {loading && <SkeletonBody cols={6} rows={3} />}
          {!loading &&
            data?.map((s) => (
              <TableRow key={s.id}>
                <TableCell className="tabular-nums">{fmtDate(s.local_date, i18n.language)}</TableCell>
                <TableCell className="tabular-nums">{fmtDateTime(s.started_at, i18n.language)}</TableCell>
                <TableCell className="tabular-nums">
                  {s.ended_at ? fmtDateTime(s.ended_at, i18n.language) : <Badge variant="brand">{t("practice.ses.open")}</Badge>}
                </TableCell>
                <TableCell>
                  {s.end_reason ? t(`practice.reason.${s.end_reason}`) : "—"}
                  {s.flags.map((f) => (
                    <Badge key={f} variant="warning" className="ml-1">
                      {t(`practice.flag.${f}`)}
                    </Badge>
                  ))}
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {/* Ochiq sessiyada raw_minutes hali yozilmagan — oxirgi "ichida" ping'gacha. */}
                  {hm(
                    s.ended_at
                      ? s.raw_minutes
                      : Math.max(0, Math.floor((Date.parse(s.last_inside_at) - Date.parse(s.started_at)) / 60000)),
                  )}
                </TableCell>
                <TableCell className="text-right font-medium tabular-nums">
                  {s.ended_at ? hm(s.credited_minutes) : "—"}
                </TableCell>
              </TableRow>
            ))}
          {!loading && !data?.length && (
            <EmptyRow cols={6} icon={<MapPin />} text={error || t("practice.ses.empty")} />
          )}
        </TableBody>
      </Table>
    </>
  );
}

function MapTab() {
  const { t } = useTranslation();
  const reqs = useApi(() => practiceApi.requirements(), []);
  const [reqId, setReqId] = useState("");
  const [status, setStatus] = useState("");
  const { data, loading, error, reload } = useApi(
    () => practiceApi.map({ requirement_id: reqId || undefined, status: status || undefined }),
    [reqId, status],
  );
  const points = data?.items ?? [];

  return (
    <Card className="gap-0 overflow-hidden py-0">
      <div className={TOOLBAR}>
        <SelectField
          size="sm"
          className="w-56"
          value={reqId || "ALL"}
          onValueChange={(v) => setReqId(v === "ALL" ? "" : v)}
          options={[
            { value: "ALL", label: t("practice.allNorms") },
            ...(reqs.data ?? []).map((r) => ({ value: r.id, label: r.title })),
          ]}
        />
        <SelectField
          size="sm"
          className="w-48"
          value={status || "ALL"}
          onValueChange={(v) => setStatus(v === "ALL" ? "" : v)}
          options={[
            { value: "ALL", label: t("practice.allStatuses") },
            ...PRACTICE_STATUSES.map((s) => ({ value: s, label: t(`practice.status.${s}`) })),
          ]}
        />
        <span className="ml-auto text-xs text-muted-foreground">
          {t("practice.map.count", { n: points.length })}
          {data && data.without_site > 0 && ` · ${t("practice.map.withoutSite", { n: data.without_site })}`}
        </span>
        <Button
          size="icon"
          variant="ghost"
          className="size-8 text-muted-foreground"
          aria-label={t("common.refresh")}
          title={t("common.refresh")}
          onClick={() => void reload()}
        >
          <RefreshCw />
        </Button>
      </div>
      <div className="space-y-2 p-3">
        {error && <p className="text-sm text-destructive">{error}</p>}
        {data?.truncated && <p className="text-xs text-warning">{t("practice.map.truncated")}</p>}
        <PracticeMap points={points} />
        {!loading && !error && !points.length && (
          <p className="text-sm text-muted-foreground">{t("practice.map.empty")}</p>
        )}
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground" aria-label={t("practice.map.legend")}>
          {PRACTICE_STATUSES.map((s) => (
            <li key={s} className="flex items-center gap-1.5">
              <span
                aria-hidden
                className="inline-block size-2.5 rounded-full"
                style={{ background: { active: "#16a34a", completed: "#2563eb", failed: "#dc2626", needs_location: "#9ca3af" }[s] }}
              />
              {t(`practice.status.${s}`)}
            </li>
          ))}
        </ul>
      </div>
    </Card>
  );
}

function NormsTab() {
  const { t, i18n } = useTranslation();
  const { me } = useAuth();
  const canManage = (me?.permissions ?? []).includes("PRACTICE_MANAGE");
  const { data, loading, error, reload } = useApi(() => practiceApi.requirements(), []);
  // `null` — yopiq, "new" — yangi norma, aks holda tahrirlanayotgan norma.
  const [editing, setEditing] = useState<Requirement | "new" | null>(null);
  const [confirmId, setConfirmId] = useState("");
  const [busy, setBusy] = useState(false);

  const remove = async (id: string) => {
    setBusy(true);
    try {
      await practiceApi.deleteRequirement(id);
      toast.success(t("practice.norm.deleted"));
      void reload();
    } catch (e) {
      // 409 — normaga arizalar bog'langan; server matni sababni aytadi.
      toast.error(errorText(e));
    } finally {
      setBusy(false);
      setConfirmId("");
    }
  };

  const cols = canManage ? 8 : 7;
  return (
    <div className="space-y-4">
      {canManage && (
        <div className="flex justify-end">
          <Button size="sm" onClick={() => setEditing("new")}>
            <Plus />
            {t("practice.norm.new")}
          </Button>
        </div>
      )}

      <Card className="gap-0 overflow-hidden py-0">
        <Table>
          <TableHeader className="bg-muted/40">
            <TableRow className="hover:bg-transparent">
              <TableHead>{t("practice.norm.col.title")}</TableHead>
              <TableHead>{t("practice.norm.col.target")}</TableHead>
              <TableHead>{t("practice.norm.col.hours")}</TableHead>
              <TableHead>{t("practice.norm.col.credits")}</TableHead>
              <TableHead>{t("practice.norm.col.rules")}</TableHead>
              <TableHead>{t("practice.norm.col.period")}</TableHead>
              <TableHead className="text-right">{t("practice.norm.col.count")}</TableHead>
              {canManage && <TableHead className="w-48" />}
            </TableRow>
          </TableHeader>
          <TableBody>
            {loading && <SkeletonBody cols={cols} />}
            {!loading &&
              data?.map((r) => (
                <TableRow key={r.id}>
                  <TableCell>
                    <span className="font-medium">{r.title}</span>
                    {!r.is_active && (
                      <Badge className="ml-2">{t("practice.norm.inactive")}</Badge>
                    )}
                  </TableCell>
                  <TableCell>
                    <span className="block">{t("practice.norm.course", { n: r.course_year })}</span>
                    <span className="block text-xs text-muted-foreground">
                      {r.program_name ?? t("practice.norm.allPrograms")}
                    </span>
                  </TableCell>
                  <TableCell className="tabular-nums">{r.required_hours}</TableCell>
                  <TableCell className="tabular-nums">{r.credits}</TableCell>
                  <TableCell className="text-xs text-muted-foreground">
                    <span className="block">{t("practice.norm.ruleMin", { n: r.min_session_minutes })}</span>
                    <span className="block">{t("practice.norm.ruleDaily", { n: r.max_daily_hours })}</span>
                    {r.window_start && r.window_end && (
                      <span className="block">
                        {t("practice.norm.ruleWindow", { from: r.window_start, to: r.window_end })}
                      </span>
                    )}
                  </TableCell>
                  <TableCell className="tabular-nums text-muted-foreground">
                    {fmtDate(r.starts_on, i18n.language)} — {fmtDate(r.ends_on, i18n.language)}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{r.practices_count}</TableCell>
                  {canManage && (
                    <TableCell className="pr-3 text-right">
                      <Button
                        size="icon"
                        variant="ghost"
                        className="size-8"
                        aria-label={t("practice.norm.edit")}
                        title={t("practice.norm.edit")}
                        onClick={() => setEditing(r)}
                      >
                        <Pencil />
                      </Button>
                      {confirmId === r.id ? (
                        <Button size="sm" variant="destructive" className="h-8" disabled={busy} onClick={() => remove(r.id)}>
                          {t("practice.norm.confirmDelete")}
                        </Button>
                      ) : (
                        <Button
                          size="icon"
                          variant="ghost"
                          className="size-8 text-muted-foreground"
                          aria-label={t("practice.norm.delete")}
                          title={t("practice.norm.delete")}
                          disabled={busy}
                          onClick={() => setConfirmId(r.id)}
                        >
                          <Trash2 />
                        </Button>
                      )}
                    </TableCell>
                  )}
                </TableRow>
              ))}
            {!loading && !data?.length && (
              <EmptyRow cols={cols} icon={<ClipboardList />} text={error || t("practice.norm.empty")} />
            )}
          </TableBody>
        </Table>
      </Card>

      <Dialog open={editing !== null} onOpenChange={(v) => !v && setEditing(null)}>
        <DialogContent className="max-w-xl">
          {editing !== null && (
            <NormForm
              init={editing === "new" ? null : editing}
              onDone={() => {
                setEditing(null);
                void reload();
              }}
            />
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

const EMPTY_NORM: RequirementBody = {
  title: "",
  course_year: 1,
  program_id: null,
  required_hours: 20,
  credits: 10,
  min_session_minutes: 60,
  max_daily_hours: 4,
  window_start: null,
  window_end: null,
  starts_on: "",
  ends_on: "",
  is_active: true,
};

/**
 * Backend (`RequirementIn`) shu shartlarda inglizcha matn bilan 422 qaytaradi —
 * xodim uni maydon nomisiz ko'rardi. Shu yerda o'z tilida aytiladi.
 */
function normProblem(f: RequirementBody): string {
  if (f.starts_on && f.ends_on && f.ends_on < f.starts_on) return "practice.norm.err.dates";
  if (!f.window_start !== !f.window_end) return "practice.norm.err.windowPair";
  if (f.window_start && f.window_end && f.window_start >= f.window_end) return "practice.norm.err.windowOrder";
  if (f.min_session_minutes > f.max_daily_hours * 60) return "practice.norm.err.minSession";
  return "";
}

function NormForm({ init, onDone }: { init: Requirement | null; onDone: () => void }) {
  const { t } = useTranslation();
  const programs = useApi(() => api.programs(), []);
  const [f, setF] = useState<RequirementBody>(() => {
    if (!init) return EMPTY_NORM;
    const { id: _id, program_name: _p, practices_count: _c, ...body } = init;
    return body;
  });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (patch: Partial<RequirementBody>) => setF((cur) => ({ ...cur, ...patch }));
  const num = (k: "required_hours" | "credits" | "min_session_minutes" | "max_daily_hours") => ({
    type: "number",
    value: String(f[k]),
    onChange: (e: React.ChangeEvent<HTMLInputElement>) => set({ [k]: Number(e.target.value) }),
  });
  const problem = normProblem(f);

  const save = async () => {
    setBusy(true);
    setErr("");
    try {
      if (init) await practiceApi.updateRequirement(init.id, f);
      else await practiceApi.createRequirement(f);
      toast.success(t(init ? "practice.norm.saved" : "practice.norm.created"));
      onDone();
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <DialogHeader>
        <DialogTitle>{t(init ? "practice.norm.edit" : "practice.norm.new")}</DialogTitle>
        <DialogDescription>{t("practice.norm.formHint")}</DialogDescription>
      </DialogHeader>

      <div className="grid grid-cols-2 gap-3">
        <div className="col-span-2">
          <Label>{t("practice.norm.f.title")}</Label>
          <Input
            value={f.title}
            maxLength={255}
            placeholder={t("practice.norm.f.titlePh")}
            onChange={(e) => set({ title: e.target.value })}
          />
        </div>
        <div>
          <Label>{t("practice.norm.f.course")}</Label>
          <SelectField
            value={String(f.course_year)}
            onValueChange={(v) => set({ course_year: Number(v) })}
            options={[1, 2, 3, 4, 5].map((n) => ({ value: String(n), label: t("practice.norm.course", { n }) }))}
          />
        </div>
        <div>
          <Label>{t("practice.norm.f.program")}</Label>
          <SelectField
            value={f.program_id ?? "ALL"}
            onValueChange={(v) => set({ program_id: v === "ALL" ? null : v })}
            options={[
              { value: "ALL", label: t("practice.norm.allPrograms") },
              ...(programs.data ?? []).map((o) => ({ value: o.id, label: o.label })),
            ]}
          />
        </div>
        <div>
          <Label>{t("practice.norm.f.required")}</Label>
          <Input {...num("required_hours")} min={1} max={2000} />
        </div>
        <div>
          <Label>{t("practice.norm.f.credits")}</Label>
          <Input {...num("credits")} min={1} max={100} />
        </div>
        <div>
          <Label>{t("practice.norm.f.daily")}</Label>
          <Input {...num("max_daily_hours")} min={1} max={24} />
        </div>
        <div>
          <Label>{t("practice.norm.f.minSession")}</Label>
          <Input {...num("min_session_minutes")} min={1} max={1440} />
        </div>
        <div>
          <Label>{t("practice.norm.f.window")}</Label>
          <div className="flex items-center gap-1.5">
            <Input
              type="time"
              value={f.window_start ?? ""}
              onChange={(e) => set({ window_start: e.target.value || null })}
            />
            <span className="text-muted-foreground">–</span>
            <Input
              type="time"
              aria-label={t("practice.norm.f.windowEnd")}
              value={f.window_end ?? ""}
              onChange={(e) => set({ window_end: e.target.value || null })}
            />
          </div>
        </div>
        <div>
          <Label>{t("practice.norm.f.starts")}</Label>
          <Input type="date" value={f.starts_on} onChange={(e) => set({ starts_on: e.target.value })} />
        </div>
        <div>
          <Label>{t("practice.norm.f.ends")}</Label>
          <Input type="date" value={f.ends_on} onChange={(e) => set({ ends_on: e.target.value })} />
        </div>
        <label className="col-span-2 flex items-center gap-2 text-sm">
          <Checkbox checked={f.is_active} onCheckedChange={(v) => set({ is_active: v === true })} />
          {t("practice.norm.f.active")}
        </label>
      </div>

      {(problem || err) && <p className="text-xs text-destructive">{problem ? t(problem) : err}</p>}

      <DialogFooter>
        <Button variant="outline" onClick={onDone}>
          {t("common.cancel")}
        </Button>
        <Button disabled={busy || !!problem || !f.title.trim() || !f.starts_on || !f.ends_on} onClick={save}>
          {t("common.save")}
        </Button>
      </DialogFooter>
    </>
  );
}

function CompaniesTab() {
  const { t } = useTranslation();
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [source, setSource] = useState("");
  const [page, setPage] = useState(0);
  const { data, loading, error, reload } = useApi(
    () => practiceApi.companies({ q: search || undefined, source: source || undefined, limit: PAGE, offset: page * PAGE }),
    [search, source, page],
  );
  const rows = data?.items ?? [];
  const filtered = Boolean(search || source);
  const reset = () => {
    setQ("");
    setSearch("");
    setSource("");
    setPage(0);
  };

  return (
    <Card className="gap-0 overflow-hidden py-0">
      <div className={TOOLBAR}>
        <form
          className="relative w-full sm:w-56"
          onSubmit={(e) => {
            e.preventDefault();
            setSearch(q.trim());
            setPage(0);
          }}
        >
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            className="h-8 pl-8"
            value={q}
            maxLength={100}
            onChange={(e) => setQ(e.target.value)}
            placeholder={t("practice.co.searchHint")}
            aria-label={t("practice.search")}
          />
        </form>
        <SelectField
          size="sm"
          className="w-48"
          value={source || "ALL"}
          onValueChange={(v) => {
            setSource(v === "ALL" ? "" : v);
            setPage(0);
          }}
          options={[
            { value: "ALL", label: t("practice.co.allSources") },
            { value: "registry", label: t("practice.source.registry") },
            { value: "student", label: t("practice.source.student") },
          ]}
        />
        {filtered && (
          <Button size="sm" variant="ghost" className="h-8 text-muted-foreground" onClick={reset}>
            <X />
            {t("students.resetFilters")}
          </Button>
        )}
        <Button
          size="icon"
          variant="ghost"
          className="ml-auto size-8 text-muted-foreground"
          aria-label={t("common.refresh")}
          title={t("common.refresh")}
          onClick={reload}
        >
          <RefreshCw />
        </Button>
      </div>

      <Table>
        <TableHeader className="bg-muted/40">
          <TableRow className="hover:bg-transparent">
            <TableHead>{t("practice.col.company")}</TableHead>
            <TableHead>{t("practice.co.col.address")}</TableHead>
            <TableHead>{t("practice.co.col.source")}</TableHead>
            <TableHead>{t("practice.co.col.status")}</TableHead>
            <TableHead className="text-right">{t("practice.co.col.students")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {loading && <SkeletonBody cols={5} />}
          {!loading &&
            rows.map((c) => (
              <TableRow key={c.id}>
                <TableCell className="max-w-64">
                  <span className="block truncate font-medium">{c.name}</span>
                  <span className="block truncate text-xs text-muted-foreground">
                    {t("practice.stir", { stir: c.stir })}
                    {c.director && ` · ${c.director}`}
                  </span>
                </TableCell>
                <TableCell className="max-w-72 whitespace-normal text-muted-foreground">
                  <span className="line-clamp-2">{c.legal_address || "—"}</span>
                </TableCell>
                <TableCell>
                  <Badge variant="outline">{t(`practice.source.${c.source}`)}</Badge>
                </TableCell>
                <TableCell>
                  <Badge variant={c.status === "active" ? "success" : "destructive"}>
                    {t(`practice.co.status.${c.status}`)}
                  </Badge>
                </TableCell>
                <TableCell className="text-right tabular-nums">{c.practices_count}</TableCell>
              </TableRow>
            ))}
          {!loading && !rows.length && (
            <EmptyRow
              cols={5}
              icon={<Building2 />}
              text={error || t(filtered ? "practice.co.noMatch" : "practice.co.empty")}
              onReset={filtered ? reset : undefined}
            />
          )}
        </TableBody>
      </Table>
      <Pager page={page} total={data?.total ?? 0} loading={loading} onPage={setPage} />
    </Card>
  );
}

function SkeletonBody({ cols, rows = 5 }: { cols: number; rows?: number }) {
  return Array.from({ length: rows }).map((_, i) => (
    <TableRow key={`s${i}`} className="hover:bg-transparent">
      <TableCell colSpan={cols} className="px-4">
        <Skeleton className="h-8 w-full" />
      </TableCell>
    </TableRow>
  ));
}

function EmptyRow({
  cols,
  icon,
  text,
  onReset,
}: {
  cols: number;
  icon: React.ReactNode;
  text: string;
  onReset?: () => void;
}) {
  const { t } = useTranslation();
  return (
    <TableRow className="hover:bg-transparent">
      <TableCell colSpan={cols} className="py-14 text-center">
        <span className="mx-auto mb-2 block w-fit text-muted-foreground/60 [&_svg]:size-8">{icon}</span>
        <p className="whitespace-normal text-sm font-medium">{text}</p>
        {onReset && (
          <Button size="sm" variant="link" onClick={onReset}>
            {t("students.resetFilters")}
          </Button>
        )}
      </TableCell>
    </TableRow>
  );
}

/** Pastki qator — backend jami sonni qaytaradi, shuning uchun "1–50 / 120". */
function Pager({
  page,
  total,
  loading,
  onPage,
}: {
  page: number;
  total: number;
  loading: boolean;
  onPage: (p: number) => void;
}) {
  const { t } = useTranslation();
  const from = total ? page * PAGE + 1 : 0;
  const to = Math.min(total, (page + 1) * PAGE);
  return (
    <div className="flex h-12 items-center gap-2 border-t px-4 text-xs text-muted-foreground">
      <span className="mr-auto tabular-nums">{t("practice.range", { from, to, total })}</span>
      <Button
        size="icon"
        variant="ghost"
        className="size-8"
        aria-label={t("students.prev")}
        disabled={page === 0 || loading}
        onClick={() => onPage(page - 1)}
      >
        <ChevronLeft />
      </Button>
      <Button
        size="icon"
        variant="ghost"
        className="size-8"
        aria-label={t("students.next")}
        disabled={to >= total || loading}
        onClick={() => onPage(page + 1)}
      >
        <ChevronRight />
      </Button>
    </div>
  );
}
