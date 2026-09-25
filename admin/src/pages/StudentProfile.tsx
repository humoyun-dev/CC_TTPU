import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { Check, ChevronRight, Download, ExternalLink, Minus, MoreHorizontal, Send, ShieldCheck, X } from "lucide-react";
import { api, ApiError, catalogLabel, type StaffStudentProfile } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { cn, fmtDate } from "@/lib/utils";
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
import { StudentMessageForm } from "@/components/StudentMessageForm";

type Profile = StaffStudentProfile;
type Doc = Profile["documents"][number];

/**
 * Talaba profili (0022) — BITTA sahifa, tablarsiz (egasi: "murakkab va
 * ma'lumotlar yetarli yoritilmagan"). Tartib xodimning savoliga mos:
 *
 *   1. Botdagi javoblari — egasining ketma-ketligi bo'yicha, raqamlangan
 *   2. Universitet ro'yxati bilan solishtirish — nima mos, nima mos emas
 *   3. Hujjatlar — AI nimani o'qidi va nega shu holatda
 *   4. Arizalar va vakansiyalar
 *   5. Qo'shimcha ma'lumotlar — bo'sh maydon SABABI bilan
 *   6. Bandlik tarixi
 *
 * Har holat oddiy tilda izohlanadi — "—" o'rniga "botda so'ralmaydi" kabi.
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

  if (loading) {
    return (
      <div className="mx-auto max-w-5xl space-y-4">
        <Skeleton className="h-4 w-48" />
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-96 w-full" />
      </div>
    );
  }
  if (error || !p) return <p className="text-sm text-destructive">{error || "—"}</p>;

  const name = `${p.first_name} ${p.last_name}`;
  const date = (v: string | null | undefined) => fmtDate(v, i18n.language);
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
  const verify = () =>
    run(async () => {
      await api.registryVerify(p.id);
      toast.success(t("regs.verified", { name }));
      reload();
    });

  return (
    <div className="mx-auto max-w-5xl space-y-4">
      <nav className="flex items-center gap-1 text-xs text-muted-foreground" aria-label="breadcrumb">
        <Link to="/students" className="hover:text-foreground hover:underline">
          {t("students.title")}
        </Link>
        <ChevronRight className="size-3" />
        <span className="text-foreground">{name}</span>
      </nav>

      {/* ── Sarlavha: kim, holati va NEGA shu holatda ── */}
      <Card className="gap-0 py-0">
        <div className="flex flex-wrap items-start gap-4 p-5">
          <span className="grid size-14 shrink-0 place-items-center rounded-full bg-brand-100 text-lg font-semibold text-brand-700">
            {(p.first_name[0] ?? "") + (p.last_name[0] ?? "")}
          </span>
          <div className="min-w-0 flex-1 space-y-1">
            <h1 className="text-xl font-semibold leading-tight">{name}</h1>
            <p className="text-sm text-muted-foreground">
              <span className="tabular-nums">{p.student_id_number}</span> · {catalogLabel(p.program, i18n.language)}
            </p>
            <p className="flex items-start gap-1.5 text-sm">
              <Dot tone={p.registry.verified ? "ok" : "warn"} className="mt-1.5" />
              <span>
                <b className="font-medium">{p.registry.verified ? t("students.verified") : t("students.unverified")}</b>
                {" — "}
                <span className="text-muted-foreground">{registryExplain(p, t, date)}</span>
              </span>
            </p>
            {p.share_with_employers === false && (
              <p className="text-sm text-muted-foreground">{t("students.noShareExplain")}</p>
            )}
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
                <DropdownMenuItem onSelect={() => run(() => api.exportStudentsCsv([p.id]))}>
                  <Download />
                  {t("students.exportCsv")}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </div>
      </Card>

      {/* ── 1. Botdagi javoblari ── */}
      <Section n={1} title={t("students.botAnswers")} hint={t("students.botAnswersHint")}>
        <BotAnswers p={p} date={date} />
      </Section>

      {/* ── 2. Universitet ro'yxati ── */}
      <Section n={2} title={t("students.registryCompare")} hint={t("students.registryCompareHint")}>
        <RegistryCompare p={p} date={date} />
      </Section>

      {/* ── 3. Hujjatlar ── */}
      <Section n={3} title={t("students.documents")} hint={t("students.documentsHint")}>
        {p.documents.length ? (
          <ul className="divide-y">
            {p.documents.map((d) => (
              <DocRow key={d.id} d={d} date={date} />
            ))}
          </ul>
        ) : (
          <Nothing text={t("students.noDocuments")} />
        )}
      </Section>

      {/* ── 4. Arizalar va vakansiyalar ── */}
      <Section n={4} title={t("students.tabApplications")} hint={t("students.applicationsHint")}>
        {p.requests.length || p.applications.length ? (
          <ul className="divide-y">
            {p.requests.map((r) => (
              <li key={r.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 px-5 py-3 text-sm">
                <span className="font-medium">
                  {t("students.helpRequest")}: {t(`requests.type_${r.type}`)}
                </span>
                <span>{t(`requests.status_${r.status}`)}</span>
                <span className="text-muted-foreground">
                  {[r.source === "registration" ? t("students.fromRegistration") : null, date(r.submitted_at)]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
                {r.staff_reply && <p className="w-full text-muted-foreground">💬 {r.staff_reply}</p>}
              </li>
            ))}
            {p.applications.map((a) => (
              <li key={a.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 px-5 py-3 text-sm">
                <Link className="font-medium hover:underline" to={`/jobs/${a.job_id}/candidates`}>
                  {a.job_title} — {a.company_name}
                </Link>
                <span>{t(`candidacy.${a.candidacy_status}`, { defaultValue: a.candidacy_status })}</span>
                <span className="text-muted-foreground">
                  {[a.match_score != null ? t("students.matchN", { n: Math.round(a.match_score) }) : null, date(a.created_at)]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <Nothing text={t("students.noApplications")} />
        )}
      </Section>

      {/* ── 5. Qo'shimcha ma'lumotlar ── */}
      <Section n={5} title={t("students.extra")} hint={t("students.extraHint")}>
        <dl className="divide-y">
          <QA q={t("students.email")} a={p.email} none={t("students.noEmail")} />
          <QA q="Telegram" a={p.telegram_linked ? t("students.linked") : null} none={t("students.noTelegramShort")} />
          <QA q={t("students.login")} a={p.login} none={t("students.noLogin")} />
          <QA q={t("students.course")} a={p.course_year} none={t("students.fromRegistry")} />
          <QA q="GPA" a={p.current_gpa} none={t("students.notAskedInBot")} />
          <QA q={t("students.gradYear")} a={p.graduation_year} none={t("students.notAskedInBot")} />
          <QA q={t("students.languageLevel")} a={p.language_level} none={t("students.languageLevelNone")} />
          <QA
            q={t("students.languages")}
            a={p.languages.length ? p.languages.map((l) => `${l.code.toUpperCase()} ${l.level}${l.verified ? " ✓" : ""}`).join(", ") : null}
            none={t("students.languagesNone")}
          />
          <QA
            q={t("students.skills")}
            a={
              p.skills.length ? (
                <span className="flex flex-wrap gap-1">
                  {p.skills.map((s) => (
                    <Badge key={s.name} variant={s.verified ? "success" : "outline"}>
                      {s.name}
                    </Badge>
                  ))}
                </span>
              ) : null
            }
            none={t("students.skillsNone")}
          />
        </dl>
      </Section>

      {/* ── 6. Bandlik tarixi ── */}
      <Section n={6} title={t("students.surveys")} hint={t("students.surveysHint")}>
        {p.surveys.length ? (
          <ol className="space-y-3 px-5 py-4">
            {p.surveys.map((s, i) => (
              <li key={s.id} className="flex gap-3 text-sm">
                <Dot tone={i === 0 ? "brand" : "muted"} className="mt-1.5" />
                <div>
                  <p className="font-medium">
                    {t(`students.emp.${s.status}`, { defaultValue: s.status })}
                    {s.company_name && (
                      <span className="font-normal text-muted-foreground">
                        {" · "}
                        {[s.company_name, s.position].filter(Boolean).join(" — ")}
                      </span>
                    )}
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {date(s.created_at)} · {t(`students.source_${s.source}`, { defaultValue: s.source })}
                  </p>
                </div>
              </li>
            ))}
          </ol>
        ) : (
          <Nothing text={t("students.noSurveys")} />
        )}
      </Section>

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

type T = ReturnType<typeof useTranslation>["t"];

/** Tasdiq holati — oddiy tilda, NEGA shu holatda ekani bilan. */
function registryExplain(p: Profile, t: T, date: (v: string | null) => string): string {
  const r = p.registry;
  if (r.verified) {
    return r.verified_by
      ? t("students.why.staff", { who: r.verified_by, date: date(r.verified_at) })
      : t("students.why.auto");
  }
  return t(`students.why.${r.check ?? "unchecked"}`, { defaultValue: t("students.why.unchecked") });
}

/** Botdagi javoblar — egasining ketma-ketligi, raqamlangan. */
function BotAnswers({ p, date }: { p: Profile; date: (v: string | null) => string }) {
  const { t, i18n } = useTranslation();
  const reg = p.registration;
  if (!reg) return <Nothing text={t("students.legacy")} />;
  const a = reg.answers;
  const docs = new Map(p.documents.map((d) => [d.id, d]));
  const has = (k: string) => Object.prototype.hasOwnProperty.call(a, k);
  const yesNo = (v: unknown) => (v === true ? t("regs.yes") : v === false ? t("regs.no") : null);
  const file = (v: unknown) => {
    if (v == null) return t("students.notSent");
    const d = docs.get(String(v));
    return d ? docStatus(d, t) : t("students.sent");
  };
  const certs = (v: unknown) => {
    const ids = Array.isArray(v) ? v : [];
    if (!ids.length) return t("students.notSent");
    return ids
      .map((id) => docs.get(String(id)))
      .map((d) => (d ? `${certLabel(d)} — ${docStatus(d, t)}` : t("students.sent")))
      .join("; ");
  };

  const steps: [string, string, ReactNode][] = [
    ["first_name", t("students.q.first_name"), a.first_name as string],
    ["last_name", t("students.q.last_name"), a.last_name as string],
    ["birth_date", t("students.q.birth_date"), date(a.birth_date as string | null)],
    ["student_id_number", t("students.q.student_id_number"), a.student_id_number as string],
    ["phone", t("students.q.phone"), a.phone as string],
    ["gender", t("students.q.gender"), a.gender ? t(`regs.value.${a.gender}`) : null],
    ["region_id", t("students.q.region_id"), p.region ? catalogLabel(p.region, i18n.language) : t("students.skipped")],
    ["program_id", t("students.q.program_id"), catalogLabel(p.program, i18n.language)],
    ["employment", t("students.q.employment"), a.employment ? t(`students.ans.${a.employment}`) : null],
  ];
  if (a.employment === "EMPLOYED") {
    steps.push(
      ["company", t("students.q.company"), a.company as string],
      ["position", t("students.q.position"), a.position as string],
      ["employment_proof", t("students.q.employment_proof"), has("employment_proof") ? file(a.employment_proof) : null],
    );
  } else if (a.employment === "UNEMPLOYED") {
    steps.push(["wants_help", t("students.q.wants_help"), yesNo(a.wants_help)]);
    if (a.wants_help === true) {
      steps.push(
        ["share_with_employers", t("students.q.share_with_employers"), yesNo(a.share_with_employers)],
        ["cv", t("students.q.cv"), has("cv") ? file(a.cv) : null],
        ["certificates", t("students.q.certificates"), has("certificates") ? certs(a.certificates) : null],
      );
    }
  }
  steps.push(["suggestion", t("students.q.suggestion"), has("suggestion") ? ((a.suggestion as string) || t("students.skipped")) : null]);

  return (
    <>
      <p className="flex items-center gap-1.5 border-b px-5 py-3 text-sm">
        <Dot tone={reg.completed_at ? "ok" : "warn"} />
        {reg.completed_at
          ? t("students.formSubmitted", { date: date(reg.completed_at) })
          : t("students.formStopped", { step: t(`students.q.${reg.step}`, { defaultValue: reg.step ?? "" }) })}
      </p>
      <ol className="divide-y">
        {steps.map(([key, q, ans], i) => (
          <li key={key} className="grid grid-cols-[2rem_1fr] gap-x-2 px-5 py-2.5 text-sm sm:grid-cols-[2rem_18rem_1fr]">
            <span className="tabular-nums text-muted-foreground">{i + 1}.</span>
            <span className="text-muted-foreground">{q}</span>
            <span className={cn("col-start-2 sm:col-start-3", ans == null || ans === "" ? "italic text-muted-foreground" : "")}>
              {ans == null || ans === "" ? t("students.notAnswered") : ans}
            </span>
          </li>
        ))}
      </ol>
    </>
  );
}

function certLabel(d: Doc): string {
  const s = d.summary ?? {};
  return [s.language_code?.toUpperCase(), s.cefr_level, s.certificate_type].filter(Boolean).join(" ") || "—";
}

/** Hujjat holati — oddiy tilda, sababi bilan. */
function docStatus(d: Doc, t: T): string {
  const base = t(`students.docWhy.${d.status}`, { defaultValue: d.status });
  const staff = d.checks?.staff_reviewed ? ` (${t("students.staffSaw")})` : "";
  return `${base}${staff}`;
}

function DocRow({ d, date }: { d: Doc; date: (v: string | null) => string }) {
  const { t } = useTranslation();
  const s = d.summary ?? {};
  const read = [
    s.certificate_type,
    s.language_code ? `${t("students.lang")}: ${s.language_code.toUpperCase()}` : null,
    s.cefr_level ? `${t("students.level")}: ${s.cefr_level}` : null,
    s.score_or_grade ? `${t("students.score")}: ${s.score_or_grade}` : null,
    s.organization,
    s.position,
    s.extracted_name ? `${t("students.nameOnDoc")}: ${s.extracted_name}` : null,
  ].filter(Boolean);
  return (
    <li className="flex gap-3 px-5 py-3 text-sm">
      <Dot
        tone={d.status === "AI_VERIFIED" ? "ok" : d.status === "REJECTED" ? "bad" : "warn"}
        className="mt-1.5"
      />
      <div className="min-w-0 flex-1 space-y-0.5">
        <p>
          <b className="font-medium">{t(`doctype.${d.doc_type}`)}</b>
          <span className="text-muted-foreground"> · {date(d.created_at)}</span>
        </p>
        <p>{docStatus(d, t)}</p>
        {d.review_notes && <p className="text-muted-foreground">{t("students.reason")}: {d.review_notes}</p>}
        {read.length > 0 && (
          <p className="text-muted-foreground">
            {t("students.aiRead")}: {read.join(" · ")}
          </p>
        )}
      </div>
      {d.download_url && (
        <Button asChild size="sm" variant="ghost" className="shrink-0">
          <a href={d.download_url} target="_blank" rel="noreferrer">
            <ExternalLink />
            {t("students.open")}
          </a>
        </Button>
      )}
    </li>
  );
}

/** Talaba yozgani va ro'yxatdagi qator — maydonma-maydon, moslik belgisi bilan. */
function RegistryCompare({ p, date }: { p: Profile; date: (v: string | null) => string }) {
  const { t } = useTranslation();
  const entry = p.registry.entries[0];
  const norm = (v: string) => v.toLowerCase().replace(/['’ʼʻ`-]/g, "").split(/\s+/).filter(Boolean);
  const words = new Set(norm(entry?.full_name ?? ""));
  const nameOk = entry ? [...norm(p.first_name), ...norm(p.last_name)].every((w) => words.has(w)) : null;
  const dateOk = entry?.birth_date && p.birth_date ? entry.birth_date === p.birth_date : null;
  const rows: [string, ReactNode, ReactNode, boolean | null][] = [
    [t("students.q.student_id_number"), p.student_id_number, entry ? p.student_id_number : t("students.notInRegistry"), entry ? true : false],
    [t("students.fullName"), name(p), entry?.full_name ?? "—", nameOk],
    [t("students.birthDate"), date(p.birth_date) || "—", entry ? date(entry.birth_date) || t("students.registryNoDate") : "—", dateOk],
  ];
  if (entry?.group_name || entry?.course_year) {
    rows.push([
      t("students.group"),
      "—",
      [entry.group_name, entry.course_year ? `${entry.course_year}-${t("students.courseShort")}` : null].filter(Boolean).join(" · "),
      null,
    ]);
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b bg-muted/40 text-left text-xs text-muted-foreground">
            <th className="px-5 py-2 font-medium" />
            <th className="px-3 py-2 font-medium">{t("students.selfReported")}</th>
            <th className="px-3 py-2 font-medium">{t("students.registryRow")}</th>
            <th className="w-10 px-3 py-2 font-medium">{t("students.matchCol")}</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {rows.map(([k, mine, theirs, ok]) => (
            <tr key={k}>
              <td className="px-5 py-2.5 text-muted-foreground">{k}</td>
              <td className="px-3 py-2.5">{mine}</td>
              <td className="px-3 py-2.5">{theirs}</td>
              <td className="px-3 py-2.5">
                {ok === null ? (
                  <Minus className="size-4 text-muted-foreground" aria-label="—" />
                ) : ok ? (
                  <Check className="size-4 text-emerald-600" aria-label="✓" />
                ) : (
                  <X className="size-4 text-destructive" aria-label="✗" />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const name = (p: Profile) => `${p.first_name} ${p.last_name}`;

function Section({ n, title, hint, children }: { n: number; title: string; hint: string; children: ReactNode }) {
  return (
    <Card className="gap-0 overflow-hidden py-0">
      <div className="border-b px-5 py-3">
        <h2 className="text-sm font-semibold">
          <span className="mr-2 tabular-nums text-muted-foreground">{n}.</span>
          {title}
        </h2>
        <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p>
      </div>
      {children}
    </Card>
  );
}

function QA({ q, a, none }: { q: string; a: ReactNode; none: string }) {
  const empty = a == null || a === "";
  return (
    <div className="grid grid-cols-1 gap-x-4 px-5 py-2.5 text-sm sm:grid-cols-[18rem_1fr]">
      <dt className="text-muted-foreground">{q}</dt>
      <dd className={empty ? "italic text-muted-foreground" : ""}>{empty ? none : a}</dd>
    </div>
  );
}

function Nothing({ text }: { text: string }) {
  return <p className="px-5 py-6 text-sm text-muted-foreground">{text}</p>;
}

function Dot({ tone, className }: { tone: "ok" | "warn" | "bad" | "brand" | "muted"; className?: string }) {
  const color = {
    ok: "bg-emerald-500",
    warn: "bg-amber-500",
    bad: "bg-destructive",
    brand: "bg-brand-500",
    muted: "bg-muted-foreground/40",
  }[tone];
  return <span className={cn("inline-block size-2 shrink-0 rounded-full", color, className)} />;
}
