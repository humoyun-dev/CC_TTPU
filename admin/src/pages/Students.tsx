import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import {
  ChevronLeft,
  ChevronRight,
  Download,
  MoreHorizontal,
  Pencil,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  Users,
  X,
} from "lucide-react";
import { api, catalogLabel, DEGREE_LEVELS, type StudentRow, errorText } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { cn, fmtDate } from "@/lib/utils";
import { academicYearLabel, academicYearStart, courseLabel, graduationYearOptions } from "@/lib/course";
import { InfoTip } from "@/components/ui/tooltip";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { StudentMessageForm as MessageForm } from "@/components/StudentMessageForm";
import { AlumniForm } from "@/components/AlumniForm";
import { Badge } from "@/components/ui/badge";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

const EMPLOYMENT = ["SEEKING", "EMPLOYED", "NOT_SEEKING", "STUDYING", "SELF_EMPLOYED", "OTHER"];
const PAGE_SIZES = [25, 50, 100];
// Kontekst panelidagi amallar — bir xil darajada (bittasi "asosiy" bo'lib ajralmaydi).
const ACTION = "h-8 text-brand-700 hover:bg-brand-100 hover:text-brand-800";

/**
 * Talabalar (0022) — korporativ jadval naqshi (Google Admin / Stripe):
 *
 *   ┌ karta ─────────────────────────────────────────────┐
 *   │ asboblar qatori: qidiruv + filtrlar  |  ↻           │  ← tanlanganda
 *   │                  ✕ 3 ta tanlandi | amallar          │    kontekst paneli
 *   ├ jadval: ☐ · talaba (avatar, ism, ID) · ... · ⋯     ┤
 *   └ pastki qator: 1–25 · sahifada 25 · ‹ ›              ┘
 *
 * Qator balandligi doim bir xil (panel almashganda jadval sakramaydi).
 * Tanlov faqat ko'rinib turgan qatorlardan — filtr/sahifa o'zgarsa tozalanadi.
 */
export function Students({ scope = "active" }: { scope?: "active" | "alumni" }) {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const { me } = useAuth();
  const perms = me?.permissions ?? [];
  const canVerify = perms.includes("PROFILE_VERIFY");
  const canMessage = perms.includes("STUDENT_MESSAGE");
  const canEdit = perms.includes("STUDENT_EDIT");
  const alumni = scope === "alumni";

  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [programId, setProgramId] = useState("");
  const [regionId, setRegionId] = useState("");
  const [verified, setVerified] = useState("");
  const [employment, setEmployment] = useState("");
  const [course, setCourse] = useState("");
  const [pageSize, setPageSize] = useState(25);
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [messageTo, setMessageTo] = useState<StudentRow[] | null>(null);
  const [alumniOf, setAlumniOf] = useState<StudentRow | null>(null);
  const [gradYear, setGradYear] = useState("");
  const [degree, setDegree] = useState("");
  const [busy, setBusy] = useState(false);

  const programs = useApi(() => api.programs(), []);
  const regions = useApi(() => api.regions(), []);
  const { data, loading, error, reload } = useApi(
    () =>
      api.searchStudents({
        newest_first: true,
        q: search || undefined,
        program_id: programId || undefined,
        region_id: regionId || undefined,
        registry_verified: verified || undefined,
        employment_status: employment || undefined,
        course_year: course || undefined,
        graduation_year: gradYear || undefined,
        degree_level: degree || undefined,
        graduated: String(scope === "alumni"),
        limit: String(pageSize),
        offset: String(page * pageSize),
      }),
    [scope, search, programId, regionId, verified, employment, course, gradYear, degree, pageSize, page],
  );

  const rows = data ?? [];
  const picked = rows.filter((r) => selected.has(r.student_id));
  const allPicked = rows.length > 0 && picked.length === rows.length;
  const filtered = Boolean(search || programId || regionId || verified || employment || course || gradYear || degree);

  // Filtr yoki sahifa o'zgarsa — birinchi sahifa va toza tanlov.
  const filter = (set: (v: string) => void) => (v: string) => {
    set(v === "ALL" ? "" : v);
    setPage(0);
    setSelected(new Set());
  };
  const resetFilters = () => {
    setQ("");
    setSearch("");
    setProgramId("");
    setRegionId("");
    setVerified("");
    setEmployment("");
    setCourse("");
    setGradYear("");
    setDegree("");
    setPage(0);
    setSelected(new Set());
  };
  const go = (next: number) => {
    setPage(next);
    setSelected(new Set());
  };
  const toggle = (id: string) =>
    setSelected((cur) => {
      const next = new Set(cur);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  const verify = (list: StudentRow[]) =>
    run(async () => {
      const r = await api.bulkVerifyStudents(list.map((x) => x.student_id));
      toast.success(t("students.verifiedN", { n: r.verified, already: r.already }));
      setSelected(new Set());
      reload();
    });
  // Tanlanganlar — faqat Excel; butun ro'yxat — sahifadagi qidiruv va filtrlar bo'yicha (qaror LN).
  const exportList = (list: StudentRow[]) => run(() => api.exportStudents(list.map((x) => x.student_id)));
  const exportAll = () =>
    run(() =>
      api.exportStudentsList({
        q: search || undefined,
        program_id: programId || undefined,
        region_id: regionId || undefined,
        registry_verified: verified || undefined,
        employment_status: employment || undefined,
        course_year: course || undefined,
        graduation_year: gradYear || undefined,
        degree_level: degree || undefined,
        graduated: String(scope === "alumni"),
      }),
    );

  const from = rows.length ? page * pageSize + 1 : 0;
  const to = page * pageSize + rows.length;
  const hasNext = rows.length === pageSize;

  return (
    <div className="space-y-4">
      <PageHeader
        title={t(scope === "alumni" ? "alumni.title" : "students.title")}
        subtitle={t(scope === "alumni" ? "alumni.subtitle" : "students.subtitle")}
      />

      <Card className="gap-0 overflow-hidden py-0">
        {/* Asboblar qatori — filtrlar YOKI tanlov amallari, balandligi bir xil. */}
        <div
          className={cn(
            "flex min-h-14 flex-wrap items-center gap-2 border-b px-3 py-2 transition-colors",
            picked.length ? "bg-brand-50 text-brand-700" : "bg-card",
          )}
        >
          {picked.length ? (
            <>
              <Button
                size="icon"
                variant="ghost"
                className="size-8 text-brand-700 hover:bg-brand-100"
                aria-label={t("students.clearSelection")}
                onClick={() => setSelected(new Set())}
              >
                <X />
              </Button>
              <span className="mr-auto text-sm font-medium">{t("students.selectedN", { n: picked.length })}</span>
              {canVerify && picked.some((r) => !r.registry_verified) && (
                <Button size="sm" variant="ghost" className={ACTION} disabled={busy} onClick={() => verify(picked)}>
                  <ShieldCheck />
                  {t("regs.verify")}
                </Button>
              )}
              {canMessage && (
                <Button size="sm" variant="ghost" className={ACTION} disabled={busy} onClick={() => setMessageTo(picked)}>
                  <Send />
                  {t("students.message")}
                </Button>
              )}
              <Button size="sm" variant="ghost" className={ACTION} disabled={busy} onClick={() => exportList(picked)}>
                <Download />
                {t("students.exportXlsx")}
              </Button>
            </>
          ) : (
            <>
              <form
                className="relative w-full sm:w-48"
                onSubmit={(e) => {
                  e.preventDefault();
                  setSearch(q.trim());
                  setPage(0);
                  setSelected(new Set());
                }}
              >
                <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  className="h-8 pl-8"
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                  placeholder={t("students.searchHint")}
                  aria-label={t("students.search")}
                />
              </form>
              <SelectField
                size="sm"
                className="w-44"
                value={programId || "ALL"}
                onValueChange={filter(setProgramId)}
                options={[
                  { value: "ALL", label: t("students.allPrograms") },
                  ...(programs.data ?? []).map((o) => ({ value: o.id, label: o.label })),
                ]}
              />
              <SelectField
                size="sm"
                className="w-40"
                value={regionId || "ALL"}
                onValueChange={filter(setRegionId)}
                options={[
                  { value: "ALL", label: t("students.allRegions") },
                  ...(regions.data ?? []).map((o) => ({ value: o.id, label: o.label })),
                ]}
              />
              <SelectField
                size="sm"
                className="w-36"
                value={verified || "ALL"}
                onValueChange={filter(setVerified)}
                options={[
                  { value: "ALL", label: t("students.anyVerification") },
                  { value: "true", label: t("students.verified") },
                  { value: "false", label: t("students.unverified") },
                ]}
              />
              <SelectField
                size="sm"
                className="w-40"
                value={employment || "ALL"}
                onValueChange={filter(setEmployment)}
                options={[
                  { value: "ALL", label: t("students.anyEmployment") },
                  ...EMPLOYMENT.map((e) => ({ value: e, label: t(`students.emp.${e}`) })),
                ]}
              />
              {scope === "active" && (
                <SelectField
                  size="sm"
                  className="w-32"
                  value={course || "ALL"}
                  onValueChange={filter(setCourse)}
                  options={[
                    { value: "ALL", label: t("students.anyCourse") },
                    ...["1", "2", "3", "4"].map((c) => ({ value: c, label: courseLabel(t, c) })),
                  ]}
                />
              )}
              {alumni && (
                <SelectField
                  size="sm"
                  className="w-44"
                  value={gradYear || "ALL"}
                  onValueChange={filter(setGradYear)}
                  options={[
                    { value: "ALL", label: t("alumni.anyYear") },
                    ...graduationYearOptions(),
                  ]}
                />
              )}
              {alumni && (
                <SelectField
                  size="sm"
                  className="w-40"
                  value={degree || "ALL"}
                  onValueChange={filter(setDegree)}
                  options={[
                    { value: "ALL", label: t("alumni.anyDegree") },
                    ...DEGREE_LEVELS.map((d) => ({ value: d, label: t(`alumni.degree.${d}`) })),
                  ]}
                />
              )}
              {filtered && (
                <Button size="sm" variant="ghost" className="h-8 text-muted-foreground" onClick={resetFilters}>
                  <X />
                  {t("students.resetFilters")}
                </Button>
              )}
              <Button
                size="sm"
                variant="outline"
                className="ml-auto h-8"
                disabled={busy}
                title={t("students.exportAllHint")}
                onClick={exportAll}
              >
                <Download />
                {t("students.exportAll")}
              </Button>
              <Button
                size="icon"
                variant="ghost"
                className="size-8 text-muted-foreground"
                aria-label={t("common.refresh")}
                title={t("common.refresh")}
                onClick={reload}
              >
                <RefreshCw />
              </Button>
            </>
          )}
        </div>

        <Table>
          <TableHeader className="bg-muted/40">
            <TableRow className="hover:bg-transparent">
              <TableHead className="w-10 pl-3 pr-1">
                <Checkbox
                  aria-label={t("students.selectAll")}
                  disabled={!rows.length}
                  checked={allPicked ? true : picked.length ? "indeterminate" : false}
                  onCheckedChange={(v) => setSelected(new Set(v === true ? rows.map((r) => r.student_id) : []))}
                />
              </TableHead>
              <TableHead>{t("students.student")}</TableHead>
              <TableHead>{t("students.program")}</TableHead>
              {alumni ? (
                <>
                  <TableHead>{t("alumni.col.year")}</TableHead>
                  <TableHead>{t("alumni.col.workplace")}</TableHead>
                  <TableHead>{t("alumni.col.study")}</TableHead>
                  <TableHead>{t("alumni.col.contact")}</TableHead>
                  <TableHead>{t("students.employment")}</TableHead>
                </>
              ) : (
                <>
                  <TableHead>
                    <span className="inline-flex items-center gap-1">
                      {t("students.course")}
                      <InfoTip>{t("students.courseRule")}</InfoTip>
                    </span>
                  </TableHead>
                  <TableHead>{t("students.phone")}</TableHead>
                  <TableHead>{t("students.employment")}</TableHead>
                  <TableHead>{t("students.verification")}</TableHead>
                  <TableHead className="text-right">{t("students.registered")}</TableHead>
                </>
              )}
              <TableHead className="w-10" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {loading &&
              Array.from({ length: 5 }).map((_, i) => (
                <TableRow key={`s${i}`} className="hover:bg-transparent">
                  <TableCell colSpan={9} className="px-4">
                    <Skeleton className="h-8 w-full" />
                  </TableCell>
                </TableRow>
              ))}
            {!loading &&
              rows.map((s) => {
                const on = selected.has(s.student_id);
                return (
                  <TableRow
                    key={s.student_id}
                    data-state={on ? "selected" : undefined}
                    className={on ? "bg-brand-50/60 hover:bg-brand-50" : undefined}
                  >
                    <TableCell className="pl-3 pr-1">
                      <Checkbox aria-label={s.student_name} checked={on} onCheckedChange={() => toggle(s.student_id)} />
                    </TableCell>
                    <TableCell>
                      <Link to={`/students/${s.student_id}`} className="group flex items-center gap-3">
                        <span className="grid size-8 shrink-0 place-items-center rounded-full bg-brand-100 text-xs font-semibold text-brand-700">
                          {initials(s.student_name)}
                        </span>
                        <span className="min-w-0">
                          <span className="block font-medium text-foreground group-hover:underline">{s.student_name}</span>
                          <span className="block text-xs text-muted-foreground">
                            {s.student_id_number}
                            {s.group_name ? ` · ${s.group_name}` : ""}
                          </span>
                        </span>
                      </Link>
                    </TableCell>
                    {/* Yo'nalish + hudud bitta ustunda: jadval ekranga sig'sin
                        (yon tomonga aylantirish korporativ jadvalda yo'q). */}
                    <TableCell className="max-w-52">
                      <span className="block truncate">{catalogLabel(s.program, i18n.language)}</span>
                      <span className="block truncate text-xs text-muted-foreground">
                        {s.region ? catalogLabel(s.region, i18n.language) : t("students.noRegion")}
                      </span>
                    </TableCell>
                    {alumni ? (
                      <>
                        <TableCell className="whitespace-nowrap tabular-nums">
                          {s.graduation_year ? academicYearLabel(s.graduation_year - 1) : "—"}
                        </TableCell>
                        <TableCell className="max-w-48">
                          <span className="block truncate">{s.alumni?.workplace || "—"}</span>
                          {s.alumni?.position ? (
                            <span className="block truncate text-xs text-muted-foreground">{s.alumni.position}</span>
                          ) : null}
                        </TableCell>
                        <TableCell className="max-w-44">
                          <span className="block truncate font-medium">
                            {s.degree_level ? t(`alumni.degree.${s.degree_level}`) : "—"}
                          </span>
                          {s.alumni?.study_place ? (
                            <span className="block truncate text-xs text-muted-foreground">{s.alumni.study_place}</span>
                          ) : null}
                        </TableCell>
                        <TableCell className="max-w-44 text-muted-foreground">
                          <span className="block truncate tabular-nums">{s.alumni?.contact || s.phone_number || "—"}</span>
                        </TableCell>
                        <TableCell>
                          <span className="block">
                            {s.employment_status ? t(`students.emp.${s.employment_status}`) : "—"}
                          </span>
                          {s.alumni?.access_granted ? (
                            <Badge variant="success" className="mt-0.5">
                              {t("alumni.accessOn")}
                            </Badge>
                          ) : null}
                        </TableCell>
                      </>
                    ) : (
                      <>
                    <TableCell>
                      <span className={cn("block", !s.course_year && "text-muted-foreground")}>
                        {courseLabel(t, s.course_year)}
                      </span>
                      {s.course_year && s.course_year < 5 ? (
                        <span className="block text-xs text-muted-foreground tabular-nums">
                          {t("students.academicYear", { year: academicYearLabel(academicYearStart()) })}
                        </span>
                      ) : null}
                      {s.course_year && s.course_year < 5 && s.graduation_year ? (
                        <span className="block text-xs text-muted-foreground">
                          {t("students.graduatesIn", { year: s.graduation_year })}
                        </span>
                      ) : null}
                    </TableCell>
                    <TableCell className="tabular-nums text-muted-foreground">{s.phone_number ?? "—"}</TableCell>
                    <TableCell>{s.employment_status ? t(`students.emp.${s.employment_status}`) : "—"}</TableCell>
                    <TableCell>
                      <StatusDot ok={s.registry_verified}>
                        {s.registry_verified ? t("students.verified") : t("students.unverified")}
                      </StatusDot>
                    </TableCell>
                    <TableCell className="text-right tabular-nums text-muted-foreground">
                      {fmtDate(s.created_at, i18n.language) || "—"}
                    </TableCell>
                      </>
                    )}
                    <TableCell className="pr-3">
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild>
                          <Button size="icon" variant="ghost" className="size-8" aria-label={t("students.actions")}>
                            <MoreHorizontal />
                          </Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end" className="w-48">
                          <DropdownMenuItem onSelect={() => navigate(`/students/${s.student_id}`)}>
                            {t("students.openProfile")}
                          </DropdownMenuItem>
                          <DropdownMenuSeparator />
                          {canVerify && !s.registry_verified && (
                            <DropdownMenuItem onSelect={() => verify([s])}>
                              <ShieldCheck />
                              {t("regs.verify")}
                            </DropdownMenuItem>
                          )}
                          {alumni && canEdit && (
                            <DropdownMenuItem onSelect={() => setAlumniOf(s)}>
                              <Pencil />
                              {t("alumni.edit")}
                            </DropdownMenuItem>
                          )}
                          {canMessage && (
                            <DropdownMenuItem onSelect={() => setMessageTo([s])}>
                              <Send />
                              {t("students.message")}
                            </DropdownMenuItem>
                          )}
                          <DropdownMenuItem onSelect={() => exportList([s])}>
                            <Download />
                            {t("students.exportXlsx")}
                          </DropdownMenuItem>
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </TableCell>
                  </TableRow>
                );
              })}
            {!loading && !rows.length && (
              <TableRow className="hover:bg-transparent">
                <TableCell colSpan={9} className="py-14 text-center">
                  <Users className="mx-auto mb-2 size-8 text-muted-foreground/60" />
                  <p className="text-sm font-medium">{error || t("students.empty")}</p>
                  {filtered && (
                    <Button size="sm" variant="link" onClick={resetFilters}>
                      {t("students.resetFilters")}
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>

        {/* Pastki qator — oraliq, sahifa hajmi, oldingi/keyingi. */}
        <div className="flex h-12 items-center gap-3 border-t px-4 text-xs text-muted-foreground">
          <span className="mr-auto tabular-nums">{t("students.range", { from, to })}</span>
          <span>{t("students.perPage")}</span>
          <SelectField
            size="sm"
            className="w-20"
            value={String(pageSize)}
            onValueChange={(v) => {
              setPageSize(Number(v));
              go(0);
            }}
            options={PAGE_SIZES.map((n) => ({ value: String(n), label: String(n) }))}
          />
          <Button
            size="icon"
            variant="ghost"
            className="size-8"
            aria-label={t("students.prev")}
            disabled={page === 0 || loading}
            onClick={() => go(page - 1)}
          >
            <ChevronLeft />
          </Button>
          <Button
            size="icon"
            variant="ghost"
            className="size-8"
            aria-label={t("students.next")}
            disabled={!hasNext || loading}
            onClick={() => go(page + 1)}
          >
            <ChevronRight />
          </Button>
        </div>
      </Card>

      <Dialog open={alumniOf !== null} onOpenChange={(v) => !v && setAlumniOf(null)}>
        <DialogContent className="max-w-xl">
          {alumniOf && (
            <AlumniForm
              studentId={alumniOf.student_id}
              name={alumniOf.student_name}
              init={alumniOf.alumni}
              degree={alumniOf.degree_level}
              onDone={(saved) => {
                setAlumniOf(null);
                if (saved) void reload();
              }}
            />
          )}
        </DialogContent>
      </Dialog>

      <Dialog open={messageTo !== null} onOpenChange={(v) => !v && setMessageTo(null)}>
        <DialogContent className="max-w-lg">
          {messageTo && (
            <MessageForm
              to={messageTo}
              onDone={() => {
                setMessageTo(null);
                setSelected(new Set());
              }}
            />
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase() ?? "")
    .join("");
}

function StatusDot({ ok, children }: { ok: boolean; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-sm">
      {/* Nuqta uchun yorqin ton: `--warning` matn uchun ataylab to'q (kontrast),
          kichik doirada esa qo'ng'ir bo'lib ko'rinadi. */}
      <span className={cn("size-2 rounded-full", ok ? "bg-emerald-500" : "bg-amber-500")} />
      {children}
    </span>
  );
}
