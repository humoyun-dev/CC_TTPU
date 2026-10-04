import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Stamp } from "lucide-react";
import { PageHeader } from "@/components/AppShell";
import { errorText } from "@/lib/api";
import { approvalsApi, type Approval } from "@/lib/apiApprovals";
import { useApi } from "@/lib/useApi";
import { fmtDateTime } from "@/lib/utils";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Badge, Register, RegisterRow } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Label, Textarea } from "@/components/ui/input";
import { Empty, ListCapNote } from "@/components/ui/empty";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { SkeletonRows } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";

type Tab = "pending" | "decided";

/**
 * Rahbar tasdig'i (0025) — bo'lim rahbarining navbati.
 *
 * Har qatorda qaror uchun KERAKLI hamma narsa bor (kim so'radi, qachon,
 * muzlatilgan sabab, ariza/ro'yxat konteksti): rahbar boshqa sahifani
 * ochmasdan hal qiladi. Tasdiq amalni SHU PAYTDA bajaradi; server xato
 * bersa (masalan rozilik qolmagan) so'rov navbatda qoladi.
 */
export function Approvals() {
  const { t } = useTranslation();
  const [tab, setTab] = useState<Tab>("pending");
  const { data, loading, error, reload } = useApi(
    () => approvalsApi.list(tab === "pending" ? { status: "PENDING" } : {}),
    [tab],
  );
  // ponytail: "Hal qilingan" — oxirgi 200 so'rovdan kutilmayotganlari;
  // eski tarix kerak bo'lsa server tomonida holat ro'yxati bo'yicha filtr.
  const rows = (data ?? []).filter((a) =>
    tab === "pending" ? a.status === "PENDING" : a.status !== "PENDING",
  );

  return (
    <div className="space-y-4">
      <PageHeader title={t("approvals.title")} subtitle={t("approvals.subtitle")} />

      <Tabs value={tab} onValueChange={(v) => setTab(v as Tab)}>
        <TabsList>
          <TabsTrigger value="pending">{t("approvals.tabPending")}</TabsTrigger>
          <TabsTrigger value="decided">{t("approvals.tabDecided")}</TabsTrigger>
        </TabsList>
      </Tabs>

      {loading && !data && <SkeletonRows rows={3} />}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      <ListCapNote count={data?.length} />
      {data && !rows.length && (
        <Empty
          icon={<Stamp />}
          title={t(tab === "pending" ? "approvals.emptyPending" : "approvals.emptyDecided")}
          description={tab === "pending" ? t("approvals.emptyPendingHint") : undefined}
        />
      )}
      {rows.length > 0 && (
        <Register>
          {rows.map((a, i) => (
            <ApprovalRow key={a.id} a={a} index={i} onDone={reload} />
          ))}
        </Register>
      )}
    </div>
  );
}

/**
 * "3 soat oldin" — tarjima kalitlari bilan. `Intl.RelativeTimeFormat` da
 * o'zbekcha ma'lumot yo'q: brauzer jimgina inglizchaga tushib, o'zbek
 * interfeysida "this minute" chiqardi.
 */
function ago(iso: string, t: (k: string, o?: Record<string, unknown>) => string): string {
  const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (mins < 1) return t("time.justNow");
  if (mins < 60) return t("time.minutesAgo", { n: mins });
  const hours = Math.round(mins / 60);
  if (hours < 24) return t("time.hoursAgo", { n: hours });
  return t("time.daysAgo", { n: Math.round(hours / 24) });
}

const STATUS_VARIANT = {
  APPROVED: "success",
  REJECTED: "warning",
  CANCELLED: "default",
  PENDING: "default",
} as const;

function ApprovalRow({ a, index, onDone }: { a: Approval; index: number; onDone: () => void }) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const pending = a.status === "PENDING";
  const tg = a.target;

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    setErr("");
    try {
      await fn();
      toast.success(ok);
      onDone();
    } catch (e) {
      // Qatorda ham qoladi: "ro'yxat o'zgargan — rad eting" kabi xabar
      // toast bilan yo'qolib ketmasligi kerak.
      const m = errorText(e);
      setErr(m);
      toast.error(m);
    } finally {
      setBusy(false);
    }
  };

  const headline =
    a.kind === "REQUEST_CLOSURE"
      ? [tg?.student_name, tg?.student_id_number].filter(Boolean).join(" · ")
      : tg?.title;
  const context = !tg
    ? t("approvals.targetGone")
    : a.kind === "REQUEST_CLOSURE"
      ? `${t(`requests.type_${tg.request_type}`, { defaultValue: tg.request_type ?? "" })} · ${t(
          `requests.status_${tg.request_status}`,
          { defaultValue: tg.request_status ?? "" },
        )}`
      : [tg.company_name, tg.job_title].filter(Boolean).join(" · ");
  const result = a.payload.result;

  return (
    <RegisterRow index={index} className="space-y-2 text-sm">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Badge variant="brand">{t(`approvals.kind_${a.kind}`)}</Badge>
        {headline && <span className="font-semibold text-foreground">{headline}</span>}
        <span className="text-xs text-muted-foreground">{context}</span>
        <span className="ml-auto text-xs text-muted-foreground" title={fmtDateTime(a.created_at)}>
          {ago(a.created_at, t)}
        </span>
        {!pending && (
          <Badge variant={STATUS_VARIANT[a.status]}>{t(`approvals.status_${a.status}`)}</Badge>
        )}
      </div>
      <p className="text-xs text-muted-foreground">
        {t("approvals.requestedBy", { name: a.requester_name ?? "—" })}
      </p>

      {a.kind === "REQUEST_CLOSURE" ? (
        <dl className="grid gap-x-3 gap-y-1 text-[13px] sm:grid-cols-[max-content_1fr]">
          <dt className="text-muted-foreground">{t("approvals.reason")}</dt>
          <dd>{a.payload.reason}</dd>
          {a.payload.staff_reply && (
            <>
              <dt className="text-muted-foreground">{t("approvals.staffReply")}</dt>
              <dd>{a.payload.staff_reply}</dd>
            </>
          )}
          {a.payload.internal_notes && (
            <>
              <dt className="text-muted-foreground">{t("approvals.internalNotes")}</dt>
              <dd>{a.payload.internal_notes}</dd>
            </>
          )}
        </dl>
      ) : (
        tg && (
          <p className="flex flex-wrap items-center gap-2 text-[13px]">
            {t("approvals.consentCount", {
              consented: tg.consented_count ?? 0,
              total: tg.member_count ?? 0,
            })}
            {/* Rozilik qaror paytida qayta tekshiriladi: roziligi yo'q a'zo
                taqdim etilmaydi — rahbar buni oldindan bilsin. */}
            {(tg.consented_count ?? 0) < (tg.member_count ?? 0) && (
              <Badge variant="warning">{t("approvals.someWithoutConsent")}</Badge>
            )}
          </p>
        )
      )}

      {!pending && (
        <div className="space-y-1 text-xs text-muted-foreground">
          <p>
            {t("approvals.decidedLine", {
              name: a.decider_name ?? "—",
              date: fmtDateTime(a.decided_at),
            })}
          </p>
          {a.decision_note && (
            <p className="rounded-sm border border-border bg-muted px-2 py-1.5">
              {t("approvals.note")}: {a.decision_note}
            </p>
          )}
          {result?.shared != null && (
            <p>
              {t("approvals.shareDone", {
                shared: result.shared,
                blocked: result.blocked?.length ?? 0,
              })}
            </p>
          )}
        </div>
      )}

      {err && <p className="text-xs text-destructive">{err}</p>}

      {pending && !rejecting && (
        <div className="flex gap-2 pt-1">
          <Button
            size="sm"
            disabled={busy}
            onClick={() => run(() => approvalsApi.approve(a.id), t("approvals.approvedToast"))}
          >
            {t("approvals.approve")}
          </Button>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => setRejecting(true)}>
            {t("approvals.reject")}
          </Button>
        </div>
      )}
      {pending && rejecting && (
        <div className="space-y-2 pt-1">
          <Label htmlFor={`reject-${a.id}`}>{t("approvals.rejectNote")}</Label>
          <Textarea
            id={`reject-${a.id}`}
            value={note}
            autoFocus
            placeholder={t("approvals.rejectNoteHint")}
            onChange={(e) => setNote(e.target.value)}
          />
          <div className="flex gap-2">
            <Button
              size="sm"
              disabled={busy || !note.trim()}
              onClick={() =>
                run(() => approvalsApi.reject(a.id, note.trim()), t("approvals.rejectedToast"))
              }
            >
              {t("approvals.confirmReject")}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={busy}
              onClick={() => {
                setRejecting(false);
                setNote("");
              }}
            >
              {t("common.cancel")}
            </Button>
          </div>
        </div>
      )}
    </RegisterRow>
  );
}
