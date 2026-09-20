import { useTranslation } from "react-i18next";
import { api } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

/**
 * Operatsion holat (reja §13).
 *
 * Nega kerak: `notification_outbox` da `FAILED` va `SKIPPED` qatorlar
 * to'planardi, lekin ularni ko'rsatadigan hech narsa yo'q edi — faqat
 * worker logi. Xodim panelda "Rozilik so'raldi: 10 ta" deb ko'rib, bir
 * hafta kutib, keyin "talabalar javob bermayapti" deb korxonaga aytardi.
 *
 * `meaning` matni MAJBURIY ko'rsatiladi: "SENT" ni "talaba o'qidi" deb
 * talqin qilish aynan shu ekranda oson bo'lardi.
 */
export function Ops() {
  const { t } = useTranslation();
  const { data, loading, error } = useApi(() => api.opsHealth(), []);

  return (
    <div className="space-y-4">
      <PageHeader title={t("ops.title")} />

      {loading && <p className="text-sm text-muted">{t("common.loading")}</p>}
      {error && <p className="text-sm text-danger">{error}</p>}

      {data && (
        <>
          <Card className={data.needs_attention ? "border-danger/50" : undefined}>
            <CardContent className="py-3">
              <p className="text-sm">
                {data.needs_attention
                  ? `⚠ ${t("ops.needsAttention", { n: data.needs_attention })}`
                  : `✅ ${t("ops.allClear")}`}
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex flex-wrap items-center gap-2 text-base">
                {t("ops.outbox")}
                {Object.entries(data.outbox.by_status).map(([k, v]) => (
                  <Badge key={k}>
                    {k}: {v}
                  </Badge>
                ))}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              {/* Noto'g'ri talqinning oldini oladi (reja §9) */}
              <p className="rounded bg-canvas p-2 text-xs text-muted">
                {data.outbox.meaning}
              </p>
              <div className="flex flex-wrap gap-2 text-xs">
                <Badge>
                  {t("ops.stuck")}: {data.outbox.stuck_pending}
                </Badge>
                <Badge>
                  {t("ops.ambiguous")}: {data.outbox.ambiguous_deliveries}
                </Badge>
                <span className="text-muted">
                  {t("ops.drainEvery", { n: data.outbox.drain_every_seconds })}
                </span>
              </div>

              {data.outbox.recent_errors.length > 0 && (
                <div className="space-y-1">
                  <p className="text-xs font-medium text-muted">{t("ops.recentErrors")}</p>
                  {data.outbox.recent_errors.map((e, i) => (
                    <div key={i} className="text-xs">
                      <span className="text-slate-400">
                        {new Date(e.created_at).toLocaleString()}
                      </span>{" "}
                      <Badge>{e.channel}</Badge>{" "}
                      <code className="text-muted">{e.template_key}</code>{" "}
                      <span className="text-muted">({e.attempts}×)</span>
                      <div className="text-danger">{e.last_error}</div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">{t("ops.followups")}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              <div className="flex flex-wrap gap-2 text-xs">
                <Badge>
                  {t("ops.active")}: {data.followups.active}
                </Badge>
                <Badge>
                  {t("ops.flagged")}: {data.followups.flagged_for_staff}
                </Badge>
                <Badge>
                  {t("ops.overdue")}: {data.followups.overdue}
                </Badge>
                {/* Egasiz vazifani hech kim ko'rmaydi — alohida son */}
                <Badge>
                  {t("ops.unassigned")}: {data.followups.unassigned}
                </Badge>
                <Badge>
                  {t("ops.dueNotSent")}: {data.followups.due_but_not_sent}
                </Badge>
                {/* Eslatma ketmagan kechikkan vazifa: beat o'chgan yoki
                    tik xato bilan tushayotgan bo'lsa shu son o'sadi */}
                <Badge>
                  {t("ops.escalationStuck")}: {data.followups.escalation_stuck}
                </Badge>
              </div>
              <p className="text-xs text-muted">
                {t("ops.tickEvery", { n: data.followups.tick_every_seconds })} ·{" "}
                {t("ops.intervals")}: {data.followups.intervals_days.join(" / ")}{" "}
                {t("ops.days")}
              </p>
              {(data.followups.due_but_not_sent > 0 ||
                data.followups.escalation_stuck > 0) && (
                <p className="text-xs text-danger">{t("ops.beatWarning")}</p>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
