import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { api, ApiError, catalogLabel } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { SkeletonRows } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

/**
 * Talaba profili (0022) — xodim bitta sahifada hamma narsani ko'radi.
 *
 * Reestr kartasi talabaning o'zi yozgan ism va sanani universitet ro'yxatidagi
 * qator bilan YONMA-YON ko'rsatadi: reestrda topilmagan yoki ismi mos kelmagan
 * talabani xodim shu yerda solishtirib, «Tasdiqlash» ni bosadi.
 */
export function StudentProfile() {
  const { t, i18n } = useTranslation();
  const { studentId = "" } = useParams();
  const { me } = useAuth();
  const canVerify = (me?.permissions ?? []).includes("PROFILE_VERIFY");
  const { data: p, loading, error, reload } = useApi(() => api.studentProfile(studentId), [studentId]);
  const [busy, setBusy] = useState(false);

  const verify = async () => {
    setBusy(true);
    try {
      await api.registryVerify(studentId);
      toast.success(t("regs.verified", { name: `${p?.first_name} ${p?.last_name}` }));
      reload();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "error");
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <SkeletonRows rows={6} />;
  if (error || !p) return <p className="text-sm text-destructive">{error || "—"}</p>;
  const date = (v: string | null) => (v ? new Date(v).toLocaleDateString(i18n.language) : "—");

  return (
    <div className="space-y-4">
      <Link to="/students" className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:underline">
        <ArrowLeft className="size-3" /> {t("students.back")}
      </Link>
      <PageHeader title={`${p.first_name} ${p.last_name}`} />

      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-muted-foreground">{p.student_id_number}</span>
        {p.registry.verified ? (
          <Badge variant="success">{t("students.verified")}</Badge>
        ) : (
          <Badge variant="warning">{t("students.unverified")}</Badge>
        )}
        {p.share_with_employers === false && <Badge>{t("students.noShare")}</Badge>}
        {!p.registry.verified && canVerify && (
          <Button size="sm" className="ml-auto" disabled={busy} onClick={verify}>
            {t("regs.verify")}
          </Button>
        )}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Section title={t("students.personal")}>
          <Field k={t("students.birthDate")} v={date(p.birth_date)} />
          <Field k={t("students.gender")} v={p.gender ? t(`regs.value.${p.gender}`) : "—"} />
          <Field k={t("students.phone")} v={p.phone_number ?? "—"} />
          <Field k={t("students.email")} v={p.email ?? "—"} />
          <Field k="Telegram" v={p.telegram_linked ? t("students.linked") : "—"} />
          <Field k={t("students.login")} v={p.login ?? "—"} />
          <Field k={t("students.registered")} v={date(p.created_at)} />
        </Section>

        <Section title={t("students.academic")}>
          <Field k={t("students.program")} v={catalogLabel(p.program, i18n.language)} />
          <Field k={t("students.region")} v={p.region ? catalogLabel(p.region, i18n.language) : "—"} />
          <Field k={t("students.course")} v={p.course_year ?? "—"} />
          <Field k={t("students.gradYear")} v={p.graduation_year ?? "—"} />
          <Field k="GPA" v={p.current_gpa ?? "—"} />
          <Field k={t("students.languageLevel")} v={p.language_level ?? "—"} />
          {p.languages.length > 0 && (
            <Field
              k={t("students.languages")}
              v={p.languages.map((l) => `${l.code.toUpperCase()} ${l.level}${l.verified ? " ✓" : ""}`).join(", ")}
            />
          )}
        </Section>

        <Section title={t("students.registry")}>
          <Field
            k={t("students.status")}
            v={
              p.registry.verified
                ? p.registry.verified_by
                  ? t("students.verifiedByStaff", { who: p.registry.verified_by })
                  : t("students.verifiedAuto")
                : p.registry.check
                  ? t(`regs.registry.${p.registry.check}`, { defaultValue: p.registry.check })
                  : t("students.unverified")
            }
          />
          <p className="text-xs text-muted-foreground">
            {t("students.selfReported")}: {p.first_name} {p.last_name} · {date(p.birth_date)}
          </p>
          {p.registry.entries.length ? (
            p.registry.entries.map((e, i) => (
              <p key={i} className="text-xs">
                {t("students.registryRow")}: <b>{e.full_name}</b> · {date(e.birth_date)}
                {e.group_name ? ` · ${e.group_name}` : ""}
                {e.course_year ? ` · ${e.course_year}-${t("students.courseShort")}` : ""}
              </p>
            ))
          ) : (
            <p className="text-xs text-muted-foreground">{t("students.noRegistryRow")}</p>
          )}
        </Section>

        <Section title={t("students.registration")}>
          {p.registration ? (
            <>
              <Field
                k={t("students.status")}
                v={
                  p.registration.completed_at
                    ? `${t("students.completed")} · ${date(p.registration.completed_at)}`
                    : `${t("regs.stoppedAt")}: ${t(`regs.step.${p.registration.step}`)}`
                }
              />
              <Field k={t("students.suggestion")} v={p.registration.suggestion ?? "—"} />
            </>
          ) : (
            <p className="text-xs text-muted-foreground">{t("students.legacy")}</p>
          )}
        </Section>
      </div>

      <Section title={t("students.surveys")}>
        {p.surveys.length ? (
          p.surveys.map((s) => (
            <p key={s.id} className="text-sm">
              <Badge>{t(`students.emp.${s.status}`, { defaultValue: s.status })}</Badge>{" "}
              {[s.company_name, s.position].filter(Boolean).join(" — ")}{" "}
              <span className="text-xs text-muted-foreground">{date(s.created_at)}</span>
            </p>
          ))
        ) : (
          <Empty />
        )}
      </Section>

      <div className="grid gap-4 lg:grid-cols-2">
        <Section title={t("students.requests")}>
          {p.requests.length ? (
            p.requests.map((r) => (
              <p key={r.id} className="text-sm">
                {t(`requests.type_${r.type}`)} · <Badge>{t(`requests.status_${r.status}`)}</Badge>{" "}
                <span className="text-xs text-muted-foreground">{date(r.submitted_at)}</span>
              </p>
            ))
          ) : (
            <Empty />
          )}
        </Section>

        <Section title={t("students.documents")}>
          {p.documents.length ? (
            p.documents.map((d) => (
              <div key={d.id} className="space-y-0.5 text-sm">
                <p>
                  {t(`doctype.${d.doc_type}`)} ·{" "}
                  <Badge variant={d.status === "AI_VERIFIED" ? "success" : d.status === "REJECTED" ? "destructive" : "warning"}>
                    {t(`students.doc.${d.status}`, { defaultValue: d.status })}
                  </Badge>{" "}
                  {d.download_url && (
                    <a className="text-xs underline" href={d.download_url} target="_blank" rel="noreferrer">
                      {t("students.open")}
                    </a>
                  )}
                </p>
                {Object.keys(d.summary).length > 0 && (
                  <p className="text-xs text-muted-foreground">{Object.values(d.summary).join(" · ")}</p>
                )}
              </div>
            ))
          ) : (
            <Empty />
          )}
        </Section>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Section title={t("students.applications")}>
          {p.applications.length ? (
            p.applications.map((a) => (
              <p key={a.id} className="text-sm">
                <Link className="hover:underline" to={`/jobs/${a.job_id}/candidates`}>
                  {a.job_title} — {a.company_name}
                </Link>{" "}
                <Badge>{t(`candidacy.${a.candidacy_status}`, { defaultValue: a.candidacy_status })}</Badge>
              </p>
            ))
          ) : (
            <Empty />
          )}
        </Section>

        <Section title={t("students.skills")}>
          {p.skills.length ? (
            <div className="flex flex-wrap gap-1">
              {p.skills.map((s) => (
                <Badge key={s.name} variant={s.verified ? "success" : "outline"}>
                  {s.name}
                </Badge>
              ))}
            </div>
          ) : (
            <Empty />
          )}
        </Section>
      </div>
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm">{title}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-1.5">{children}</CardContent>
    </Card>
  );
}

function Field({ k, v }: { k: string; v: ReactNode }) {
  return (
    <p className="flex gap-2 text-sm">
      <span className="w-40 shrink-0 text-muted-foreground">{k}</span>
      <span>{v}</span>
    </p>
  );
}

function Empty() {
  const { t } = useTranslation();
  return <p className="text-xs text-muted-foreground">{t("students.none")}</p>;
}

