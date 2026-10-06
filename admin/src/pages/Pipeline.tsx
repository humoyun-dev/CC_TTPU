import { useTranslation } from "react-i18next";
import { api } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { ListCapNote } from "@/components/ui/empty";

/**
 * Nomzodlik bosqichlari (0005) — KETMA-KETLIK.
 *
 * Ilgari o'n bitta holat bir xil kulrang kataklarning to'ri edi: ketma-ketlik
 * ham, chiqish nuqtalari ham ko'rinmasdi, ustiga-ustak xom enum kodlari
 * (`INTERNAL`, `SHARED`) chiziladi — garchi lokalda tarjimasi bo'lsa ham.
 *
 * Endi ikki narsa AJRATILGAN, chunki ular boshqa-boshqa narsa:
 *   `FLOW`  — nomzod bosib o'tadigan yo'l (ichki tayyorlashdan ish
 *             boshlashgacha); shkala ostidagi to'ldirilgan segment "shu
 *             bosqichga yetgan odam bor" degani;
 *   `EXITS` — yo'ldan CHIQISH holatlari. Ular bosqich emas: ularni
 *             ketma-ketlikka qo'yish "rad etish — taklifdan keyingi qadam"
 *             degan yolg'on o'qishni beradi.
 */
const FLOW = [
  "INTERNAL",
  "INVITED",
  "CONSENTED",
  "SHARED",
  "INTERVIEW",
  "OFFERED",
  "STARTED",
] as const;

const EXITS = ["DECLINED", "REJECTED", "WITHDRAWN", "CANCELLED"] as const;

export function Pipeline() {
  const { t } = useTranslation();
  const { data, loading, error } = useApi(() => api.pipeline(), []);

  return (
    <div className="space-y-4">
      <PageHeader
        title={t("pipeline.title")}
        actions={data ? <span className="text-sm text-muted-foreground">{data.length}</span> : undefined}
      />
      {loading && <SkeletonRows rows={4} />}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      <ListCapNote count={data?.length} />
      {data?.map((j) => {
        const exits = EXITS.filter((s) => (j.counts[s] ?? 0) > 0);
        return (
          <Card key={j.job_id}>
            <CardHeader className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
              <CardTitle>
                {j.title} <span className="font-normal text-muted-foreground">— {j.company_name}</span>
              </CardTitle>
              <span className="text-xs text-muted-foreground">
                {t("pipeline.total")} <span className="font-semibold text-foreground">{j.total}</span>
              </span>
            </CardHeader>
            <CardContent>
              <ol className="flex items-stretch">
                {FLOW.map((s) => {
                  const n = j.counts[s] ?? 0;
                  return (
                    <li key={s} className="min-w-0 flex-1 pr-3 last:pr-0">
                      <div
                        className={
                          "text-[19px] font-semibold leading-none " +
                          (n > 0 ? "text-foreground" : "text-muted-foreground/50")
                        }
                      >
                        {n}
                      </div>
                      <div className="mt-1 min-h-8 text-[11px] leading-tight text-muted-foreground">
                        {t(`candidacy.${s}`)}
                      </div>
                      {/* Shkala: bosqichga yetgan nomzod bo'lsa segment
                          to'ladi. Yo'l qay darajada bosib o'tilgani BIR
                          QARASHDA ko'rinadi — bu sahifaning butun maqsadi. */}
                      <div
                        aria-hidden="true"
                        className={"mt-1.5 h-[3px] " + (n > 0 ? "bg-brand-600" : "bg-border")}
                      />
                    </li>
                  );
                })}
              </ol>

              {exits.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 border-t border-border pt-2.5 text-xs text-muted-foreground">
                  {exits.map((s) => (
                    <span key={s}>
                      {t(`candidacy.${s}`)}{" "}
                      <span className="font-semibold text-foreground">{j.counts[s]}</span>
                    </span>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}
