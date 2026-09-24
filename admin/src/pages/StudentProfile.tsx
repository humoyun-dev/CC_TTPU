import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { Check, ChevronRight, Download, ExternalLink, Minus, MoreHorizontal, Send, ShieldCheck, X } from "lucide-react";
import { api, ApiError, catalogLabel, type StaffStudentProfile } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";
import { Badge, Card } from "@/components/ui/card";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { StudentMessageForm } from "@/components/StudentMessageForm";

/**
 * Talaba profili (0022) — korporativ yozuv sahifasi (Google Admin / Salesforce):
 *
 *   Talabalar › Ism Familiya
 *   ┌ sarlavha: avatar · ism · ID · holat ··········· amallar ┐
 *   └ asosiy faktlar: yo'nalish · hudud · telefon · sana      ┘
 *   [Umumiy] [Hujjatlar N] [Arizalar N] [Tarix]
 *
 * "Universitet ro'yxati" kartasi talaba yozganini ro'yxatdagi qator bilan
 * MAYDONMA-MAYDON solishtiradi — xodim tasdiqlashdan oldin nima mos
 * kelmaganini bir qarashda ko'radi.
 */
export function StudentProfile() {
  const { t, i18n } = useTranslation();
  const { studentId = "" } = useParams();
  const { me } = useAuth();
  const perms = me?.permissions ?? [];
  const canVerify = perms.includes("PROFILE_VERIFY");
  const canMessage = perms.includes("STUDENT_MESSAGE");
  const { data: p, loading, error, reload } = useApi(() => api.studentProfile(studentId), [studentId]);
  const [busy, setBusy] = useState(false);
  const [messaging, setMessaging] = useState(false);

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "error");
    } finally {
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-4 w-48" />
        <Skeleton className="h-36 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }
  if (error || !p) return <p className="text-sm text-destructive">{error || "—"}</p>;

  const name = `${p.first_name} ${p.last_name}`;
  const date = (v: string | null) => (v ? new Date(v).toLocaleDateString(i18n.language) : "—");
  const verify = () =>
    run(async () => {
      await api.registryVerify(p.id);
      toast.success(t("regs.verified", { name }));
      reload();
    });
  const exportCsv = () => run(() => api.exportStudentsCsv([p.id]));
  const openApps = p.requests.length + p.applications.length;

  return (
    <div className="space-y-4">
      {/* Navigatsiya yo'li */}
      <nav className="flex items-center gap-1 text-xs text-muted-foreground" aria-label="breadcrumb">
        <Link to="/students" className="hover:text-foreground hover:underline">
          {t("students.title")}
        </Link>
        <ChevronRight className="size-3" />
        <span className="text-foreground">{name}</span>
      </nav>

      {/* Sarlavha kartasi */}
      <Card className="gap-0 py-0">
        <div className="flex flex-wrap items-start gap-4 p-5">
          <span className="grid size-14 shrink-0 place-items-center rounded-full bg-brand-100 text-lg font-semibold text-brand-700">
            {(p.first_name[0] ?? "") + (p.last_name[0] ?? "")}
          </span>
          <div className="min-w-0 flex-1">
            <h1 className="text-xl font-semibold leading-tight text-foreground">{name}</h1>
            <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground">
              <span className="tabular-nums">{p.student_id_number}</span>
              <StatusDot ok={p.registry.verified}>
                {p.registry.verified ? t("students.verified") : t("students.unverified")}
              </StatusDot>
              {p.share_with_employers === false && <Badge variant="outline">{t("students.noShare")}</Badge>}
            </div>
          </div>
          <div className="flex items-center gap-2">
            {!p.registry.verified && canVerify && (
              <Button size="sm" disabled={busy} onClick={verify}>
                <ShieldCheck />
                {t("regs.verify")}
              </Button>
            )}
            {canMessage && (
              // O'chiq tugma SABABINI aytadi (o'chiq elementda `title` ko'rinmaydi — o'ramda).
              <span title={p.telegram_linked ? undefined : t("students.noTelegramHint")}>
                <Button size="sm" variant="outline" disabled={busy || !p.telegram_linked} onClick={() => setMessaging(true)}>
                  <Send />
                  {t("students.message")}
                </Button>
              </span>
            )}
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button size="icon" variant="outline" className="size-8" aria-label={t("students.actions")}>
                  <MoreHorizontal />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-48">
                <DropdownMenuItem onSelect={exportCsv}>
                  <Download />
                  {t("students.exportCsv")}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </div>
        {/* Asosiy faktlar — bir qarashda */}
        <dl className="grid grid-cols-2 border-t sm:grid-cols-4">
          <Fact k={t("students.program")} v={catalogLabel(p.program, i18n.language)} />
          <Fact k={t("students.region")} v={p.region ? catalogLabel(p.region, i18n.language) : "—"} />
          <Fact k={t("students.phone")} v={p.phone_number ?? "—"} mono />
          <Fact k={t("students.registered")} v={date(p.created_at)} mono />
        </dl>
      </Card>

      <Tabs defaultValue="overview">
        <TabsList>
          <TabsTrigger value="overview">{t("students.tabOverview")}</TabsTrigger>
          <TabsTrigger value="documents">
            {t("students.documents")} <Count n={p.documents.length} />
          </TabsTrigger>
          <TabsTrigger value="applications">
            {t("students.tabApplications")} <Count n={openApps} />
          </TabsTrigger>
          <TabsTrigger value="history">{t("students.tabHistory")}</TabsTrigger>
        </TabsList>

        {/* ── Umumiy ── */}
        <TabsContent value="overview" className="mt-4 grid gap-4 lg:grid-cols-3">
          <div className="space-y-4 lg:col-span-2">
            <Panel title={t("students.personal")}>
              <DL>
                <Row k={t("students.birthDate")} v={date(p.birth_date)} />
                <Row k={t("students.gender")} v={p.gender ? t(`regs.value.${p.gender}`) : "—"} />
                <Row k={t("students.phone")} v={p.phone_number ?? "—"} />
                <Row k={t("students.email")} v={p.email ?? "—"} />
                <Row k="Telegram" v={p.telegram_linked ? t("students.linked") : "—"} />
                <Row k={t("students.login")} v={p.login ?? "—"} />
              </DL>
            </Panel>
            <Panel title={t("students.academic")}>
              <DL>
                <Row k={t("students.program")} v={catalogLabel(p.program, i18n.language)} />
                <Row k={t("students.course")} v={p.course_year ?? "—"} />
                <Row k={t("students.gradYear")} v={p.graduation_year ?? "—"} />
                <Row k="GPA" v={p.current_gpa ?? "—"} />
                <Row k={t("students.languageLevel")} v={p.language_level ?? "—"} />
                <Row
                  k={t("students.languages")}
                  v={
                    p.languages.length
                      ? p.languages.map((l) => `${l.code.toUpperCase()} ${l.level}${l.verified ? " ✓" : ""}`).join(", ")
                      : "—"
                  }
                />
              </DL>
            </Panel>
            <Panel title={t("students.skills")}>
              {p.skills.length ? (
                <div className="flex flex-wrap gap-1.5 px-4 py-3">
                  {p.skills.map((s) => (
                    <Badge key={s.name} variant={s.verified ? "success" : "outline"}>
                      {s.name}
                    </Badge>
                  ))}
                </div>
              ) : (
                <Empty />
              )}
            </Panel>
          </div>

          <div className="space-y-4">
            <Panel title={t("students.registry")}>
              <div className="px-4 pt-3 text-sm">
                {p.registry.verified ? (
                  <StatusDot ok>
                    {p.registry.verified_by
                      ? t("students.verifiedByStaff", { who: p.registry.verified_by })
                      : t("students.verifiedAuto")}
                  </StatusDot>
                ) : (
                  <StatusDot ok={false}>
                    {p.registry.check
                      ? t(`regs.registry.${p.registry.check}`, { defaultValue: p.registry.check })
                      : t("students.unverified")}
                  </StatusDot>
                )}
              </div>
              <RegistryCompare p={p} date={date} />
            </Panel>
            <Panel title={t("students.registration")}>
              {p.registration ? (
                <DL>
                  <Row
                    k={t("students.status")}
                    v={
                      p.registration.completed_at
                        ? `${t("students.completed")} · ${date(p.registration.completed_at)}`
                        : `${t("regs.stoppedAt")}: ${t(`regs.step.${p.registration.step}`)}`
                    }
                  />
                  <Row k={t("students.suggestion")} v={p.registration.suggestion ?? "—"} />
                </DL>
              ) : (
                <p className="px-4 py-3 text-sm text-muted-foreground">{t("students.legacy")}</p>
              )}
            </Panel>
          </div>
        </TabsContent>

        {/* ── Hujjatlar ── */}
        <TabsContent value="documents" className="mt-4">
          <Panel>
            {p.documents.length ? (
              <Table>
                <TableHeader className="bg-muted/40">
                  <TableRow className="hover:bg-transparent">
                    <TableHead className="pl-4">{t("students.docType")}</TableHead>
                    <TableHead>{t("students.status")}</TableHead>
                    <TableHead>{t("students.aiSummary")}</TableHead>
                    <TableHead className="text-right">{t("students.uploaded")}</TableHead>
                    <TableHead className="w-10" />
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {p.documents.map((d) => (
                    <TableRow key={d.id}>
                      <TableCell className="pl-4 font-medium">{t(`doctype.${d.doc_type}`)}</TableCell>
                      <TableCell>
                        <StatusDot ok={d.status === "AI_VERIFIED"} bad={d.status === "REJECTED"}>
                          {t(`students.doc.${d.status}`, { defaultValue: d.status })}
                        </StatusDot>
                      </TableCell>
                      <TableCell className="max-w-72 truncate text-muted-foreground">
                        {Object.values(d.summary).join(" · ") || "—"}
                      </TableCell>
                      <TableCell className="text-right tabular-nums text-muted-foreground">{date(d.created_at)}</TableCell>
                      <TableCell className="pr-3">
                        {d.download_url && (
                          <Button asChild size="icon" variant="ghost" className="size-8">
                            <a href={d.download_url} target="_blank" rel="noreferrer" aria-label={t("students.open")}>
                              <ExternalLink />
                            </a>
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            ) : (
              <Empty />
            )}
          </Panel>
        </TabsContent>

        {/* ── Arizalar ── */}
        <TabsContent value="applications" className="mt-4 space-y-4">
          <Panel title={t("students.requests")}>
            {p.requests.length ? (
              <Table>
                <TableHeader className="bg-muted/40">
                  <TableRow className="hover:bg-transparent">
                    <TableHead className="pl-4">{t("students.requestType")}</TableHead>
                    <TableHead>{t("students.status")}</TableHead>
                    <TableHead>{t("students.source")}</TableHead>
                    <TableHead className="text-right">{t("students.submitted")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {p.requests.map((r) => (
                    <TableRow key={r.id}>
                      <TableCell className="pl-4 font-medium">{t(`requests.type_${r.type}`)}</TableCell>
                      <TableCell>{t(`requests.status_${r.status}`)}</TableCell>
                      <TableCell className="text-muted-foreground">
                        {r.source === "registration" ? t("students.fromRegistration") : "—"}
                      </TableCell>
                      <TableCell className="text-right tabular-nums text-muted-foreground">{date(r.submitted_at)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            ) : (
              <Empty />
            )}
          </Panel>
          <Panel title={t("students.applications")}>
            {p.applications.length ? (
              <Table>
                <TableHeader className="bg-muted/40">
                  <TableRow className="hover:bg-transparent">
                    <TableHead className="pl-4">{t("students.vacancy")}</TableHead>
                    <TableHead>{t("students.company")}</TableHead>
                    <TableHead>{t("students.status")}</TableHead>
                    <TableHead className="text-right">{t("students.match")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {p.applications.map((a) => (
                    <TableRow key={a.id}>
                      <TableCell className="pl-4 font-medium">
                        <Link className="hover:underline" to={`/jobs/${a.job_id}/candidates`}>
                          {a.job_title}
                        </Link>
                      </TableCell>
                      <TableCell className="text-muted-foreground">{a.company_name}</TableCell>
                      <TableCell>{t(`candidacy.${a.candidacy_status}`, { defaultValue: a.candidacy_status })}</TableCell>
                      <TableCell className="text-right tabular-nums">
                        {a.match_score != null ? `${Math.round(a.match_score)}%` : "—"}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            ) : (
              <Empty />
            )}
          </Panel>
        </TabsContent>

        {/* ── Tarix ── */}
        <TabsContent value="history" className="mt-4">
          <Panel title={t("students.surveys")}>
            {p.surveys.length ? (
              <ol className="relative space-y-4 px-4 py-4">
                {p.surveys.map((s, i) => (
                  <li key={s.id} className="flex gap-3">
                    <span
                      className={cn(
                        "mt-1.5 size-2 shrink-0 rounded-full",
                        i === 0 ? "bg-brand-500" : "bg-muted-foreground/40",
                      )}
                    />
                    <div className="text-sm">
                      <p className="font-medium">
                        {t(`students.emp.${s.status}`, { defaultValue: s.status })}
                        {s.company_name && (
                          <span className="font-normal text-muted-foreground">
                            {" "}
                            · {[s.company_name, s.position].filter(Boolean).join(" — ")}
                          </span>
                        )}
                      </p>
                      <p className="text-xs text-muted-foreground tabular-nums">
                        {date(s.created_at)} · {t(`students.source_${s.source}`, { defaultValue: s.source })}
                      </p>
                    </div>
                  </li>
                ))}
              </ol>
            ) : (
              <Empty />
            )}
          </Panel>
        </TabsContent>
      </Tabs>

      <Dialog open={messaging} onOpenChange={setMessaging}>
        <DialogContent className="max-w-lg">
          {messaging && (
            <StudentMessageForm to={[{ student_id: p.id, student_name: name }]} onDone={() => setMessaging(false)} />
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

/** Talaba yozgani va ro'yxatdagi qator — maydonma-maydon, moslik belgisi bilan. */
function RegistryCompare({ p, date }: { p: StaffStudentProfile; date: (v: string | null) => string }) {
  const { t } = useTranslation();
  const entry = p.registry.entries[0];
  if (!entry) return <p className="px-4 py-3 text-sm text-muted-foreground">{t("students.noRegistryRow")}</p>;
  const norm = (v: string) => v.toLowerCase().replace(/['’ʼʻ`-]/g, "").split(/\s+/).filter(Boolean);
  const words = new Set(norm(entry.full_name));
  const nameOk = [...norm(p.first_name), ...norm(p.last_name)].every((w) => words.has(w));
  const dateOk = entry.birth_date && p.birth_date ? entry.birth_date === p.birth_date : null;
  return (
    <Table>
      <TableHeader>
        <TableRow className="hover:bg-transparent">
          <TableHead className="pl-4" />
          <TableHead>{t("students.selfReported")}</TableHead>
          <TableHead>{t("students.registryRow")}</TableHead>
          <TableHead className="w-8" />
        </TableRow>
      </TableHeader>
      <TableBody className="text-xs">
        <TableRow className="hover:bg-transparent">
          <TableCell className="pl-4 text-muted-foreground">{t("students.fullName")}</TableCell>
          <TableCell className="whitespace-normal">{`${p.first_name} ${p.last_name}`}</TableCell>
          <TableCell className="whitespace-normal">{entry.full_name}</TableCell>
          <TableCell><Match ok={nameOk} /></TableCell>
        </TableRow>
        <TableRow className="hover:bg-transparent">
          <TableCell className="pl-4 text-muted-foreground">{t("students.birthDate")}</TableCell>
          <TableCell className="tabular-nums">{date(p.birth_date)}</TableCell>
          <TableCell className="tabular-nums">{date(entry.birth_date)}</TableCell>
          <TableCell><Match ok={dateOk} /></TableCell>
        </TableRow>
        {(entry.group_name || entry.course_year) && (
          <TableRow className="hover:bg-transparent">
            <TableCell className="pl-4 text-muted-foreground">{t("students.group")}</TableCell>
            <TableCell>—</TableCell>
            <TableCell>
              {[entry.group_name, entry.course_year ? `${entry.course_year}-${t("students.courseShort")}` : null]
                .filter(Boolean)
                .join(" · ")}
            </TableCell>
            <TableCell />
          </TableRow>
        )}
      </TableBody>
    </Table>
  );
}

function Match({ ok }: { ok: boolean | null }) {
  if (ok === null) return <Minus className="size-4 text-muted-foreground" />;
  return ok ? <Check className="size-4 text-emerald-600" /> : <X className="size-4 text-destructive" />;
}

function StatusDot({ ok, bad = false, children }: { ok: boolean; bad?: boolean; children: ReactNode }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={cn("size-2 rounded-full", ok ? "bg-emerald-500" : bad ? "bg-destructive" : "bg-amber-500")} />
      {children}
    </span>
  );
}

function Panel({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <Card className="gap-0 overflow-hidden py-0">
      {title && (
        <div className="border-b px-4 py-3">
          <h2 className="text-sm font-semibold text-foreground">{title}</h2>
        </div>
      )}
      {children}
    </Card>
  );
}

function DL({ children }: { children: ReactNode }) {
  return <dl className="divide-y">{children}</dl>;
}

function Row({ k, v }: { k: string; v: ReactNode }) {
  return (
    <div className="grid grid-cols-3 gap-4 px-4 py-2.5 text-sm">
      <dt className="text-muted-foreground">{k}</dt>
      <dd className="col-span-2 text-foreground">{v}</dd>
    </div>
  );
}

function Fact({ k, v, mono = false }: { k: string; v: ReactNode; mono?: boolean }) {
  return (
    <div className="border-r px-5 py-3 last:border-r-0">
      <dt className="text-xs text-muted-foreground">{k}</dt>
      <dd className={cn("mt-0.5 truncate text-sm font-medium text-foreground", mono && "tabular-nums")}>{v}</dd>
    </div>
  );
}

function Count({ n }: { n: number }) {
  return n ? (
    <span className="ml-1.5 rounded-full bg-muted px-1.5 text-[11px] font-medium tabular-nums text-muted-foreground">
      {n}
    </span>
  ) : null;
}

function Empty() {
  const { t } = useTranslation();
  return <p className="px-4 py-8 text-center text-sm text-muted-foreground">{t("students.none")}</p>;
}
