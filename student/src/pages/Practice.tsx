import { useTranslation } from "react-i18next";
import { MapPin } from "lucide-react";
import { api, type PracticeOverview } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Badge, Card, CardContent, Register, RegisterRow } from "@/components/ui/card";
import { Alert, AlertDescription, LoadError } from "@/components/ui/alert";
import { Empty } from "@/components/ui/empty";
import { Progress } from "@/components/ui/progress";
import { SkeletonRows } from "@/components/ui/skeleton";
import { fmtDateTime } from "@/lib/utils";

/**
 * Majburiy amaliyot — talabaning o'z progressi (qaror LO).
 *
 * Sahifa faqat O'QIYDI: soatni tizim Telegram jonli joylashuvidan yozadi,
 * veb'da yozish yo'li ataylab yo'q (aks holda talaba soatni qo'lda
 * "to'ldira" olardi).
 *
 * Ochiq sessiya `counted` ga QO'SHILIB ko'rsatiladi: bot jonli xabari ham
 * shunday, ya'ni ikki joyda ikki xil son chiqmasin.
 */
function useHm() {
  const { t } = useTranslation();
  // Nol qismlar tushiriladi ("0 soat 47 daq" emas, "47 daq"): ayniqsa mobilda
  // qisqa matn satrga bo'linib ketmaydi va tezroq o'qiladi.
  return (minutes: number | null | undefined) => {
    const m = Math.max(0, Math.round(minutes ?? 0));
    const h = Math.floor(m / 60);
    const rest = m % 60;
    const parts = [];
    if (h) parts.push(t("practice.hours", { h }));
    if (rest || !h) parts.push(t("practice.minutes", { m: rest }));
    return parts.join(" ");
  };
}

export function Practice() {
  const { t } = useTranslation();
  const { data, loading, error, reload } = useApi(() => api.myPractice(), []);

  return (
    <div className="space-y-4">
      <PageHeader title={t("practice.title")} />
      {loading && !data && <SkeletonRows rows={3} />}
      {error && <LoadError error={error} onRetry={reload} />}
      {data && <Body data={data} />}
    </div>
  );
}

function Body({ data }: { data: PracticeOverview }) {
  const { t } = useTranslation();
  const hm = useHm();
  const { requirement: req, practice: p } = data;

  if (!req)
    return (
      <Empty icon={<MapPin />} title={t("practice.none")} description={t("practice.noneHint")} />
    );

  const norm = t("practice.norm", {
    hours: req.required_hours,
    from: req.starts_on.split("-").reverse().join("."),
    to: req.ends_on.split("-").reverse().join("."),
  });
  if (!p)
    return (
      <Alert variant="info">
        <AlertDescription>
          {norm}
          <br />
          {t("practice.notApplied")}
        </AlertDescription>
      </Alert>
    );

  const open = p.open_session?.minutes ?? 0;
  const counted = p.counted_minutes + open;
  const pct = p.required_minutes ? Math.min(100, (counted / p.required_minutes) * 100) : 0;

  return (
    <>
      <Card>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="font-medium">{p.company?.name}</div>
              <div className="text-xs text-muted-foreground">{norm}</div>
            </div>
            <Badge
              variant={
                p.status === "failed" ? "destructive" : p.status === "completed" ? "success" : "brand"
              }
            >
              {t(`practice.status.${p.status}`, { defaultValue: p.status })}
            </Badge>
          </div>

          <div className="space-y-1.5">
            <div className="flex items-baseline justify-between text-sm">
              <span className="text-muted-foreground">{t("practice.counted")}</span>
              <span className="font-semibold tabular-nums">
                {hm(counted)} / {hm(p.required_minutes)}
              </span>
            </div>
            <Progress value={pct} aria-label={t("practice.counted")} />
          </div>

          {p.status !== "completed" && (
            <div className="grid grid-cols-2 gap-3 text-sm">
              <Stat
                label={t("practice.today")}
                value={t("practice.todayOf", {
                  today: hm(p.today_minutes + open),
                  daily: hm(p.max_daily_minutes),
                })}
              />
              <Stat
                label={t("practice.remaining")}
                value={`${hm(Math.max(0, p.required_minutes - counted))} · ${t("practice.daysLeft", { n: p.days_left })}`}
              />
            </div>
          )}

          {p.open_session && (
            <Alert variant={p.open_session.in_grace ? "warning" : "info"}>
              <AlertDescription>
                {p.open_session.in_grace
                  ? t("practice.grace")
                  : t("practice.openNow", { m: hm(open) })}
              </AlertDescription>
            </Alert>
          )}
          {p.status === "needs_location" && (
            <Alert variant="info">
              <AlertDescription>{t("practice.needsLocation")}</AlertDescription>
            </Alert>
          )}
          {p.status === "completed" && (
            <Alert variant="success">
              <AlertDescription>{t("practice.completed")}</AlertDescription>
            </Alert>
          )}
          {p.status === "failed" && (
            <Alert variant="destructive">
              <AlertDescription>{t("practice.failed")}</AlertDescription>
            </Alert>
          )}
          {p.status === "active" && p.needed_per_day_minutes && (
            // Limitdan oshib ketadigan tezlik — OGOHLANTIRISH (alohida blok):
            // oddiy kulrang matn bo'lsa talaba uni o'tkazib yuborardi.
            p.pace_impossible ? (
              <Alert variant="warning">
                <AlertDescription>
                  {t("practice.paceHard", {
                    need: hm(p.needed_per_day_minutes),
                    daily: hm(p.max_daily_minutes),
                  })}
                </AlertDescription>
              </Alert>
            ) : (
              <p className="text-sm text-muted-foreground">
                {t("practice.pace", { need: hm(p.needed_per_day_minutes) })}
              </p>
            )
          )}
        </CardContent>
      </Card>

      {p.status === "active" && (
        <p className="text-sm text-muted-foreground">{t("practice.howTo")}</p>
      )}

      <section className="space-y-2">
        <h2 className="text-sm font-medium">{t("practice.recent")}</h2>
        <Register>
          {[...p.recent_days].reverse().map((d, i) => {
            // Bugungi qatorga ochiq sessiya ham qo'shiladi — tepadagi "Bugun" kartasi
            // shunday hisoblaydi; aks holda bitta kun uchun ikki joyda ikki son
            // ("1 daq" va "·") chiqardi. Server `recent_days` ni faqat yopilgan
            // sessiyalardan beradi, oxirgi element — bugun.
            const minutes = d.minutes + (i === 0 ? open : 0);
            return (
              <RegisterRow key={d.date} index={i} className="flex justify-between text-sm">
                <span>{d.date.split("-").reverse().slice(0, 2).join(".")}</span>
                <span className="tabular-nums text-muted-foreground">
                  {minutes ? hm(minutes) : "·"}
                </span>
              </RegisterRow>
            );
          })}
        </Register>
      </section>

      <section className="space-y-2">
        <h2 className="text-sm font-medium">{t("practice.sessions")}</h2>
        {!data.sessions.length ? (
          <p className="text-sm text-muted-foreground">{t("practice.noSessions")}</p>
        ) : (
          <Register>
            {data.sessions.map((s, i) => (
              <RegisterRow key={s.id} index={i} className="space-y-0.5 text-sm">
                <div className="flex justify-between">
                  <span className="whitespace-nowrap">{fmtDateTime(s.started_at)}</span>
                  <span className="tabular-nums">
                    {s.ended_at
                      ? t("practice.sessionRaw", { raw: s.raw_minutes, credited: hm(s.credited_minutes) })
                      : t("practice.sessionOpen")}
                  </span>
                </div>
                {s.end_reason && (
                  <div className="text-xs text-muted-foreground">
                    {t(`practice.reason.${s.end_reason}`, { defaultValue: s.end_reason })}
                  </div>
                )}
              </RegisterRow>
            ))}
          </Register>
        )}
      </section>
    </>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-md border bg-muted/30 px-3 py-2">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="font-medium tabular-nums">{value}</div>
    </div>
  );
}
