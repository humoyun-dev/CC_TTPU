import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  api,
  catalogLabel,
  LIST_STATUSES,
  type AccessLog,
  type ActiveProcess,
  type CandidateList,
  type EmployerLink,
  type StudentRow,
  errorText,
} from "@/lib/api";
import { approvalsApi } from "@/lib/apiApprovals";
import { courseLabel } from "@/lib/course";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Users } from "lucide-react";
import { Empty, ListCapNote } from "@/components/ui/empty";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Input, Label } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import { Checkbox } from "@/components/ui/checkbox";
import { toast } from "@/components/ui/sonner";

/* Radix `Select` bo'sh satrni qiymat deb qabul qilmaydi. */
const NONE = "__none__";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { fmtDate, fmtDateTime } from "@/lib/utils";

/**
 * Nomzodlar ro'yxatlari (reja §8).
 *
 * Oqim: DRAFT (a'zo yig'ish, talabaga JIM) -> rozilik so'rash (INVITED +
 * birinchi xabar) -> talaba javobi (CONSENTED/DECLINED) -> korxonaga taqdim
 * etish (SHARED).
 *
 * "Taqdim etish" tugmasi rozilikni serverda qayta tekshiradi; UI'dagi
 * `has_active_consent` faqat KO'RSATMA — unga tayanib qaror qabul qilinmaydi.
 */
export function Lists() {
  const { t } = useTranslation();
  const [status, setStatus] = useState("");
  const [openId, setOpenId] = useState<string | null>(null);
  const { data, loading, error, reload } = useApi(
    () => api.candidateLists({ status: status || undefined }),
    [status],
  );
  const { data: companies } = useApi(() => api.companies(), []);
  const { data: jobs } = useApi(() => api.jobs(), []);

  const [form, setForm] = useState({ company_id: "", title: "", job_id: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const create = async () => {
    setBusy(true);
    setErr("");
    try {
      await api.createCandidateList({
        company_id: form.company_id,
        title: form.title,
        job_id: form.job_id || null,
      });
      setForm({ company_id: "", title: "", job_id: "" });
      reload();
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader title={t("lists.title")} />

      <Card>
        <CardHeader>
          <CardTitle>{t("lists.newTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <div>
            <Label>{t("lists.company")}</Label>
            <SelectField
              value={form.company_id || NONE}
              onValueChange={(v) => setForm({ ...form, company_id: v === NONE ? "" : v })}
              options={[
                { value: NONE, label: "—" },
                ...(companies ?? []).map((c) => ({ value: c.id, label: c.name })),
              ]}
            />
          </div>
          <div>
            <Label>{t("lists.job")}</Label>
            <SelectField
              value={form.job_id || NONE}
              onValueChange={(v) => setForm({ ...form, job_id: v === NONE ? "" : v })}
              options={[
                { value: NONE, label: t("lists.jobOptional") },
                ...(jobs ?? [])
                  .filter((j) => !form.company_id || j.company_id === form.company_id)
                  .map((j) => ({ value: j.id, label: j.title })),
              ]}
            />
            {/* Vakansiyasiz ro'yxat tuzilishi mumkin, lekin rozilik so'rash
                uchun u SHART — server 409 beradi. Xodim buni oldin bilsin. */}
            {!form.job_id && (
              <p className="mt-1 text-xs text-muted-foreground">{t("lists.jobNeededForConsent")}</p>
            )}
          </div>
          <div>
            <Label>{t("lists.listTitle")}</Label>
            <Input
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
            />
          </div>
          <div className="flex items-end">
            <Button
              className="w-full"
              disabled={busy || !form.company_id || !form.title.trim()}
              onClick={create}
            >
              {t("lists.create")}
            </Button>
          </div>
          {err && <p className="col-span-full text-xs text-destructive">{err}</p>}
        </CardContent>
      </Card>

      <div className="flex items-center gap-2">
        <span className="text-xs font-medium text-muted-foreground">{t("lists.status")}</span>
        <SelectField
          className="w-40"
          value={status || NONE}
          onValueChange={(v) => setStatus(v === NONE ? "" : v)}
          options={[
            { value: NONE, label: t("common.all") },
            ...LIST_STATUSES.map((s) => ({ value: s, label: t(`lists.status_${s}`) })),
          ]}
        />
      </div>

      {loading && <SkeletonRows rows={3} />}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      <ListCapNote count={data?.length} />
      {data && !data.length && <Empty icon={<Users />} title={t("lists.empty")} />}

      {data?.map((l) => (
        <ListCard
          key={l.id}
          list={l}
          open={openId === l.id}
          onToggle={() => setOpenId(openId === l.id ? null : l.id)}
          onChanged={reload}
        />
      ))}
    </div>
  );
}

function ListCard({
  list,
  open,
  onToggle,
  onChanged,
}: {
  list: CandidateList;
  open: boolean;
  onToggle: () => void;
  onChanged: () => void;
}) {
  const { t } = useTranslation();
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const active = list.members.filter((m) => !m.removed_at);
  const consented = active.filter((m) => m.has_active_consent).length;
  const awaiting = active.filter((m) => m.awaiting_employer).length;

  const act = (fn: () => Promise<unknown>, done?: (r: unknown) => string) => async () => {
    setBusy(true);
    setErr("");
    setMsg("");
    try {
      const r = await fn();
      if (done) setMsg(done(r));
      onChanged();
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2 text-base">
          {list.title}
          <span className="font-normal text-muted-foreground">
            {list.company_name}
            {list.job_title ? ` · ${list.job_title}` : ""}
          </span>
          {/* Taqdim etish rahbar tasdig'ini kutmoqda (0025) — xato emas, kutish. */}
          {list.pending_approval && (
            <Badge variant="warning" className="ml-auto">
              {t("approvals.pendingBadge")}
            </Badge>
          )}
          <Badge className={list.pending_approval ? "" : "ml-auto"}>
            {t(`lists.status_${list.status}`)}
          </Badge>
          <Badge>
            {consented}/{active.length} {t("lists.consented")}
          </Badge>
          {/* Yon ustundagi son shu a'zolardan — ro'yxat yopiq ko'rinishda ham ajralsin. */}
          {awaiting > 0 && (
            <Badge variant="signal" className="tabular-nums">
              {awaiting} · {t("lists.awaitingEmployer")}
            </Badge>
          )}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {list.shared_at && (
          <p className="text-xs text-muted-foreground">
            {t("lists.sharedAt")}: {fmtDateTime(list.shared_at)}
          </p>
        )}
        {list.closure_reason && (
          <p className="text-xs text-muted-foreground">
            {t("lists.closedReason")}: {list.closure_reason}
          </p>
        )}

        <div className="space-y-1">
          {active.map((m) => (
            <div key={m.id} className="flex flex-wrap items-center gap-2 text-xs">
              <span className="font-medium text-foreground">{m.full_name}</span>
              <span className="text-muted-foreground">
                {m.student_id_number} · {courseLabel(t, m.course_year)}
              </span>
              {m.candidacy_status && (
                <Badge>{t(`candidacy.${m.candidacy_status}`, { defaultValue: m.candidacy_status })}</Badge>
              )}
              {m.awaiting_employer && <Badge variant="signal">{t("lists.awaitingEmployer")}</Badge>}
              {m.has_active_consent ? (
                <Badge variant="success">{t("lists.consentActive")}</Badge>
              ) : (
                <Badge>⏳ {t("lists.consentMissing")}</Badge>
              )}
              {list.status !== "SHARED" && list.status !== "CLOSED" && (
                <button
                  type="button"
                  className="ml-auto text-muted-foreground hover:text-destructive"
                  onClick={async () => {
                    const reason = window.prompt(t("lists.removeReason") ?? "");
                    if (!reason) return;
                    await act(() => api.removeListMember(list.id, m.id, reason))();
                  }}
                >
                  ×
                </button>
              )}
            </div>
          ))}
          {/* Olib tashlanganlar — tarix, alohida va xiraroq */}
          {list.members
            .filter((m) => m.removed_at)
            .map((m) => (
              <div key={m.id} className="flex items-center gap-2 text-xs text-muted-foreground">
                <span className="line-through">{m.full_name}</span>
                <span>{m.removal_reason}</span>
              </div>
            ))}
        </div>

        {err && <p className="text-xs text-destructive">{err}</p>}
        {msg && <p className="text-xs text-brand-700">{msg}</p>}

        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" onClick={onToggle}>
            {open ? t("lists.hideSearch") : t("lists.addMember")}
          </Button>
          {list.status !== "CLOSED" && list.status !== "SHARED" && (
            <Button
              size="sm"
              variant="outline"
              disabled={busy || !active.length}
              onClick={act(
                () => api.requestListConsent(list.id),
                (r) => {
                  const x = r as { invited: number; skipped: number };
                  return t("lists.consentAsked", { invited: x.invited, skipped: x.skipped });
                },
              )}
            >
              {t("lists.requestConsent")}
            </Button>
          )}
          {list.status !== "CLOSED" && list.status !== "SHARED" && (
            <Button
              size="sm"
              disabled={busy || !consented || Boolean(list.pending_approval)}
              onClick={act(
                () => api.shareList(list.id),
                (r) => {
                  const x = r as Awaited<ReturnType<typeof api.shareList>>;
                  // Rahbar tasdig'iga ketdi: hali HECH KIM taqdim etilmagan.
                  if (x.pending_approval) {
                    toast.info(t("approvals.sentForApproval"));
                    return t("approvals.sentForApproval");
                  }
                  return t("lists.shareResult", {
                    shared: x.shared,
                    blocked: x.blocked.length,
                  });
                },
              )}
            >
              {t("lists.share")}
            </Button>
          )}
          {list.pending_approval && (
            <Button
              size="sm"
              variant="ghost"
              disabled={busy}
              onClick={act(
                () => approvalsApi.cancel(list.pending_approval!.id),
                () => t("approvals.withdrawnToast"),
              )}
            >
              {t("approvals.withdraw")}
            </Button>
          )}
          {list.status !== "CLOSED" && (
            <Button
              size="sm"
              variant="outline"
              disabled={busy}
              onClick={async () => {
                const reason = window.prompt(t("lists.closeReason") ?? "");
                if (!reason) return;
                await act(() => api.closeList(list.id, reason))();
              }}
            >
              {t("lists.close")}
            </Button>
          )}
        </div>

        {open && <MemberSearch list={list} onAdded={onChanged} />}

        {/* Havolalar FAQAT taqdim etilgan ro'yxatda — server ham 409 beradi. */}
        {list.status === "SHARED" && <LinkPanel listId={list.id} />}
      </CardContent>
    </Card>
  );
}

/**
 * Korxona havolalari (reja §10).
 *
 * XOM TOKEN faqat yaratish/rotatsiya javobida keladi va boshqa hech qayerda
 * saqlanmaydi — shuning uchun u DARHOL va ALOHIDA ko'rsatiladi, "nusxa olish"
 * ogohlantirishi bilan. Ro'yxatda esa faqat prefiks bor.
 */
function LinkPanel({ listId }: { listId: string }) {
  const { t } = useTranslation();
  const { data, loading, reload } = useApi(() => api.employerLinks(listId), [listId]);
  const [fresh, setFresh] = useState<string | null>(null);
  const [logsFor, setLogsFor] = useState<string | null>(null);
  const [logs, setLogs] = useState<AccessLog[] | null>(null);
  const [err, setErr] = useState("");

  const act = (fn: () => Promise<unknown>) => async () => {
    setErr("");
    try {
      // TO'LIQ havolani ko'rsatamiz: xodim uni korxonaga AYNAN shu
      // holda yuboradi. Nisbiy yo'l bo'lsa hostni o'zi qo'shishi kerak
      // edi va bir martalik token uchun xato qilish oson.
      const r = (await fn()) as { url?: string; url_path?: string };
      if (r?.url ?? r?.url_path) setFresh(r.url ?? r.url_path ?? null);
      reload();
    } catch (e) {
      setErr(errorText(e));
    }
  };

  const showLogs = (id: string) => async () => {
    setErr("");
    setLogsFor(id);
    try {
      setLogs(await api.employerLinkLogs(id));
    } catch (e) {
      setErr(errorText(e));
    }
  };

  return (
    <div className="space-y-2 rounded-lg border border-border bg-muted p-3">
      <div className="flex items-center gap-2">
        <span className="text-xs font-medium text-muted-foreground">{t("link.title")}</span>
        <Button size="sm" variant="outline" onClick={act(() => api.issueEmployerLink(listId))}>
          + {t("link.issue")}
        </Button>
      </div>

      {/* Xom token — BIR MARTALIK. Bu blok ataylab ko'zga tashlanadi. */}
      {fresh && (
        <div className="rounded border border-signal/50 bg-signal/10 p-2">
          <p className="text-xs font-medium">{t("link.copyOnce")}</p>
          <code className="mt-1 block break-all text-xs">{fresh}</code>
          <Button
            size="sm"
            variant="outline"
            className="mt-2"
            onClick={async () => {
              // Clipboard HTTPS'siz yoki ruxsatsiz rad etadi — indamay o'tmasin.
              try {
                await navigator.clipboard.writeText(fresh);
              } catch {
                setErr(t("link.copyFailed"));
              }
            }}
          >
            {t("link.copy")}
          </Button>
        </div>
      )}

      {err && <p className="text-xs text-destructive">{err}</p>}
      {loading && <p className="text-xs text-muted-foreground">{t("common.loading")}</p>}
      {data && !data.length && <p className="text-xs text-muted-foreground">{t("link.none")}</p>}

      {data?.map((l) => (
        <LinkRow
          key={l.id}
          link={l}
          onRevoke={act(() => api.revokeEmployerLink(l.id))}
          onRotate={act(() => api.rotateEmployerLink(l.id))}
          onLogs={showLogs(l.id)}
        />
      ))}

      {logsFor && logs && (
        <div className="space-y-1 border-t border-border pt-2">
          {/* Reja §10: jurnal havola OCHILGANINI bildiradi, aniq shaxsning
              ko'rganini TASDIQLAMAYDI. Bu matn hisobotda noto'g'ri talqin
              qilinmasligi uchun shu yerda turadi. */}
          <p className="text-xs text-muted-foreground">{t("link.logsDisclaimer")}</p>
          {!logs.length && <p className="text-xs text-muted-foreground">{t("link.noLogs")}</p>}
          {logs.map((g) => (
            <div key={g.id} className="flex flex-wrap items-center gap-2 text-xs">
              <span className="text-muted-foreground/70">
                {fmtDateTime(g.created_at)}
              </span>
              {/* Amal va rad sababi — kodlar (`VIEW`, `link_revoked`), matn tarjimadan. */}
              <Badge>{t(`link.action_${g.action}`, { defaultValue: g.action })}</Badge>
              {g.outcome && g.outcome !== "ok" ? (
                <Badge>⛔ {t(`link.deny_${g.outcome}`, { defaultValue: g.outcome })}</Badge>
              ) : (
                <span className="text-muted-foreground">{t("link.outcomeOk")}</span>
              )}
              {g.ip && <span className="text-muted-foreground">{g.ip}</span>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function LinkRow({
  link,
  onRevoke,
  onRotate,
  onLogs,
}: {
  link: EmployerLink;
  onRevoke: () => void;
  onRotate: () => void;
  onLogs: () => void;
}) {
  const { t } = useTranslation();
  const expired = new Date(link.expires_at) <= new Date();
  const dead = Boolean(link.revoked_at) || expired;

  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <code className="rounded bg-card px-1.5 py-0.5">{link.token_prefix}…</code>
      <span className="text-muted-foreground">
        {t("link.until")} {fmtDate(link.expires_at)}
      </span>
      {link.revoked_at && <Badge>{t("link.revoked")}</Badge>}
      {!link.revoked_at && expired && <Badge>{t("link.expired")}</Badge>}
      {link.rotated_from_id && <Badge>{t("link.rotated")}</Badge>}
      <button type="button" className="text-muted-foreground underline" onClick={onLogs}>
        {t("link.logs")}
      </button>
      {!dead && (
        <>
          <button type="button" className="text-muted-foreground underline" onClick={onRotate}>
            {t("link.rotate")}
          </button>
          <button type="button" className="text-destructive underline" onClick={onRevoke}>
            {t("link.revoke")}
          </button>
        </>
      )}
    </div>
  );
}

/** Talaba qidiruvi + qo'shish. Filtrlar reja §8 dagi ro'yxat bo'yicha. */
function MemberSearch({ list, onAdded }: { list: CandidateList; onAdded: () => void }) {
  const { t, i18n } = useTranslation();
  const [f, setF] = useState({
    q: "",
    min_gpa: "",
    language_level: "",
    skill: "",
    unverifiedOnly: false,
  });
  const [rows, setRows] = useState<StudentRow[] | null>(null);
  const [processes, setProcesses] = useState<Record<string, ActiveProcess[]>>({});
  const [err, setErr] = useState("");
  const inList = new Set(list.members.filter((m) => !m.removed_at).map((m) => m.student_id));

  const search = async () => {
    setErr("");
    try {
      setRows(
        await api.searchStudents({
          q: f.q || undefined,
          min_gpa: f.min_gpa || undefined,
          language_level: f.language_level || undefined,
          skill: f.skill || undefined,
          // Faqat tasdiqlanmaganlar — ularni chaqirib tasdiqlash uchun
          // ro'yxati kerak (0016 dagi `idx_students_unmatched`).
          registry_verified: f.unverifiedOnly ? "false" : undefined,
        }),
      );
    } catch (e) {
      setErr(errorText(e));
    }
  };

  const add = (studentId: string) => async () => {
    setErr("");
    try {
      await api.addListMember(list.id, studentId);
      onAdded();
    } catch (e) {
      setErr(errorText(e));
    }
  };

  /** Boshqa korxonalardagi faol jarayonlar (reja §8) — qo'shishdan oldin. */
  const loadProcesses = (studentId: string) => async () => {
    setErr("");
    try {
      const p = await api.otherActiveProcesses(studentId, list.id);
      setProcesses((prev) => ({ ...prev, [studentId]: p }));
    } catch (e) {
      setErr(errorText(e));
    }
  };

  return (
    <div className="space-y-2 rounded-lg border border-border bg-muted p-3">
      <div className="grid grid-cols-2 gap-2 md:grid-cols-5">
        <Input
          placeholder={t("lists.searchName") ?? ""}
          value={f.q}
          onChange={(e) => setF({ ...f, q: e.target.value })}
        />
        <Input
          placeholder={t("lists.minGpa") ?? ""}
          value={f.min_gpa}
          onChange={(e) => setF({ ...f, min_gpa: e.target.value })}
        />
        <SelectField
          value={f.language_level || NONE}
          onValueChange={(v) => setF({ ...f, language_level: v === NONE ? "" : v })}
          options={[
            { value: NONE, label: t("lists.anyLanguage") },
            ...["A1", "A2", "B1", "B2", "C1", "C2"].map((l) => ({
              value: l,
              label: `${l}+`,
            })),
          ]}
        />
        <Input
          placeholder={t("lists.skill") ?? ""}
          value={f.skill}
          onChange={(e) => setF({ ...f, skill: e.target.value })}
        />
        <Button size="sm" onClick={search}>
          {t("lists.search")}
        </Button>
      </div>
      <label className="flex items-center gap-2 text-xs text-muted-foreground">
        <Checkbox
          checked={f.unverifiedOnly}
          onCheckedChange={(v) => setF({ ...f, unverifiedOnly: v === true })}
        />
        {t("lists.unverifiedOnly")}
      </label>

      {err && <p className="text-xs text-destructive">{err}</p>}
      {rows && !rows.length && <p className="text-xs text-muted-foreground">{t("lists.noStudents")}</p>}

      {rows?.map((s) => (
        <div key={s.student_id} className="flex flex-wrap items-center gap-2 text-xs">
          <span className="font-medium text-foreground">{s.student_name}</span>
          {/* Universitet ro'yxatida topilmagan talaba (0016). Bu MAN QILMAYDI
              — xodim sababini biladi (reestr to'liq emas), lekin korxonaga
              taqdim etishdan oldin ko'rishi kerak. */}
          {!s.registry_verified && (
            <Badge variant="warning">{t("lists.notInRegistry")}</Badge>
          )}
          <span className="text-muted-foreground">
            {s.student_id_number} · {catalogLabel(s.program, i18n.language)} · {courseLabel(t, s.course_year)} · GPA{" "}
            {s.current_gpa ?? "—"}
            {s.language_level ? ` · ${s.language_level}` : ""}
          </span>
          {s.verified_skills.length > 0 && <Badge variant="success">{s.verified_skills.join(", ")}</Badge>}
          {s.unverified_skills.length > 0 && (
            <span className="text-muted-foreground">({s.unverified_skills.join(", ")})</span>
          )}
          {processes[s.student_id]?.length ? (
            <Badge>
              {t("lists.otherProcesses")}:{" "}
              {processes[s.student_id].map((p) => p.company).join(", ")}
            </Badge>
          ) : (
            <button
              type="button"
              className="text-muted-foreground underline"
              onClick={loadProcesses(s.student_id)}
            >
              {t("lists.checkProcesses")}
            </button>
          )}
          <Button
            size="sm"
            variant="outline"
            className="ml-auto"
            disabled={inList.has(s.student_id)}
            onClick={add(s.student_id)}
          >
            {inList.has(s.student_id) ? t("lists.alreadyIn") : t("lists.add")}
          </Button>
        </div>
      ))}
    </div>
  );
}
