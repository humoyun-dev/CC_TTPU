import { useTranslation } from "react-i18next";
import { api } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Progress } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { InfoTip } from "@/components/ui/tooltip";
import { fmtDateTime } from "@/lib/utils";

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

      {loading && (
        <div className="grid gap-4 sm:grid-cols-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-32 w-full" />
          ))}
        </div>
      )}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {data && (
        <>
          {/* Emoji o'rniga rangli belgi: emoji platformaga qarab har xil
              chiziladi va ish tizimida o'yinchoqdek ko'rinadi. */}
          <Card className={data.needs_attention ? "border-destructive" : undefined}>
            <CardContent className="flex items-center gap-2.5 py-2.5">
              <span
                aria-hidden="true"
                className={
                  "h-2.5 w-2.5 shrink-0 rounded-sm " +
                  (data.needs_attention ? "bg-destructive" : "bg-emerald-600")
                }
              />
              <p className="text-sm">
                {data.needs_attention
                  ? t("ops.needsAttention", { n: data.needs_attention })
                  : t("ops.allClear")}
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="flex flex-wrap items-center gap-2 text-base">
                {t("ops.outbox")}
                {Object.entries(data.outbox.by_status).map(([k, v]) => (
                  <Badge key={k}>
                    {t(`ops.outbox_${k}`, { defaultValue: k })}: {v}
                  </Badge>
                ))}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              {/* Noto'g'ri talqinning oldini oladi (reja §9). Matn uzun,
                  lekin bir marta o'qiladi — shuning uchun izoh oynasida. */}
              <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <InfoTip>{data.outbox.meaning}</InfoTip>
                {t("ops.meaningShort")}
              </p>
              <div className="flex flex-wrap gap-2 text-xs">
                <Badge>
                  {t("ops.stuck")}: {data.outbox.stuck_pending}
                </Badge>
                <Badge>
                  {t("ops.ambiguous")}: {data.outbox.ambiguous_deliveries}
                </Badge>
                <span className="text-muted-foreground">
                  {t("ops.drainEvery", { n: data.outbox.drain_every_seconds })}
                </span>
              </div>

              {data.outbox.recent_errors.length > 0 && (
                <div className="space-y-1">
                  <p className="text-xs font-medium text-muted-foreground">{t("ops.recentErrors")}</p>
                  {data.outbox.recent_errors.map((e, i) => (
                    <div key={i} className="text-xs">
                      <span className="text-muted-foreground/70">
                        {fmtDateTime(e.created_at)}
                      </span>{" "}
                      <Badge>{e.channel}</Badge>{" "}
                      <code className="text-muted-foreground">{e.template_key}</code>{" "}
                      <span className="text-muted-foreground">({e.attempts}×)</span>
                      <div className="text-destructive">{e.last_error}</div>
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
              <p className="text-xs text-muted-foreground">
                {t("ops.tickEvery", { n: data.followups.tick_every_seconds })} ·{" "}
                {t("ops.intervals")}: {data.followups.intervals_days.join(" / ")}{" "}
                {t("ops.days")}
              </p>
              {(data.followups.due_but_not_sent > 0 ||
                data.followups.escalation_stuck > 0) && (
                <Alert variant="warning"><AlertDescription>{t("ops.beatWarning")}</AlertDescription></Alert>
              )}
            </CardContent>
          </Card>

          {/* Vektor so'rovdan tashqarida hisoblanadi (0013): AI o'lsa
              foydalanuvchi buni KO'RMAYDI — shuning uchun shu yerda
              ko'rinishi shart, aks holda saralash jimgina eskirgan
              vektorlar bilan ishlayverardi. */}
          <Card>
            <CardHeader>
              <CardTitle className="text-base">{t("ops.embeddings")}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              <div className="flex flex-wrap gap-2 text-xs">
                <Badge>
                  {t("ops.embStudents")}: {data.embeddings.students.pending}
                </Badge>
                <Badge>
                  {t("ops.embJobs")}: {data.embeddings.jobs.pending}
                </Badge>
                <Badge>
                  {t("ops.embKnowledge")}: {data.embeddings.knowledge.pending}
                </Badge>
                <Badge>
                  {t("ops.stuck")}:{" "}
                  {data.embeddings.students.stuck + data.embeddings.jobs.stuck +
                    data.embeddings.knowledge.stuck}
                </Badge>
              </div>
              <p className="text-xs text-muted-foreground">
                {t("ops.embMeaning", { n: data.embeddings.stuck_after_minutes })}
              </p>
              {data.embeddings.needs_attention > 0 && (
                <Alert variant="warning"><AlertDescription>{t("ops.embWarning")}</AlertDescription></Alert>
              )}
            </CardContent>
          </Card>

          {/* Har AI chaqiruvi pul turadi (0015). Chegara 80% ga yetganda
              ogohlantiriladi: "tugadi" xabari allaqachon kechikkan xabar. */}
          <Card>
            <CardHeader>
              <CardTitle className="flex flex-wrap items-center gap-2 text-base">
                {t("ops.ai")}
                <Badge>
                  {data.ai.ishlatilgan}
                  {data.ai.chegara > 0 ? ` / ${data.ai.chegara}` : ""}
                </Badge>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              {/* Chegaraga qancha qolgani — son emas, SHKALA: "1840 / 2000"
                  ni o'qib ulushini hisoblash kerak, chiziq esa darhol
                  ko'rsatadi. */}
              {data.ai.chegara > 0 && (
                <Progress
                  value={Math.min(100, (data.ai.ishlatilgan / data.ai.chegara) * 100)}
                  className={data.ai.needs_attention ? "[&>div]:bg-signal" : undefined}
                />
              )}
              {/* Pul QAYERGA ketayotgani — usul bo'yicha taqsimot */}
              <div className="flex flex-wrap gap-2 text-xs">
                {Object.entries(data.ai.usullar).map(([k, v]) => (
                  <Badge key={k}>
                    {k}: {v}
                  </Badge>
                ))}
              </div>
              {/* Qaysi model javob bergani va Claude'ning taxminiy narxi (qaror LI):
                  arzon model ko'p ishlayotgani shu yerda ko'rinadi. */}
              {Object.keys(data.ai.modellar).length > 0 && (
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="text-muted-foreground">{t("ops.aiModels")}</span>
                  {Object.entries(data.ai.modellar).map(([k, v]) => (
                    <Badge key={k}>
                      {k}: {v}
                    </Badge>
                  ))}
                  {data.ai.claude_usd > 0 && (
                    <span className="text-muted-foreground">
                      {t("ops.aiClaudeCost", { usd: data.ai.claude_usd.toFixed(4) })}
                    </span>
                  )}
                </div>
              )}
              <p className="text-xs text-muted-foreground">
                {data.ai.chegara > 0
                  ? t("ops.aiLimit", { n: data.ai.chegara })
                  : t("ops.aiUnlimited")}{" "}
                · {data.ai.sana}
              </p>
              {data.ai.needs_attention > 0 && (
                <Alert variant="warning"><AlertDescription>{t("ops.aiWarning")}</AlertDescription></Alert>
              )}
            </CardContent>
          </Card>

          {/* Talabalar reestri (0016). Bo'sh reestr — JIM nosozlik: tizim
              ishlaydi, lekin har yangi talaba "tasdiqlab bo'lmadi" xabarini
              oladi va hech kim buni sezmaydi. */}
          <Card>
            <CardHeader>
              <CardTitle className="flex flex-wrap items-center gap-2 text-base">
                {t("ops.registry")}
                <Badge>{data.registry.active}</Badge>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              <div className="flex flex-wrap gap-2 text-xs">
                <Badge variant={data.registry.unverified_students > 0 ? "warning" : "outline"}>
                  {t("ops.registryUnverified")}: {data.registry.unverified_students}
                </Badge>
                <Badge>
                  {t("ops.registryArchived")}: {data.registry.archived}
                </Badge>
                {data.registry.duplicate_ids > 0 && (
                  <Badge variant="warning">
                    {t("ops.registryDuplicates")}: {data.registry.duplicate_ids}
                  </Badge>
                )}
              </div>
              <p className="text-xs text-muted-foreground">{t("ops.registryMeaning")}</p>
              {data.registry.needs_attention > 0 && (
                <Alert variant="destructive">
                  <AlertDescription>{t("ops.registryEmpty")}</AlertDescription>
                </Alert>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
