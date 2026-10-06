import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, catalogLabel, errorText } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Briefcase, Check } from "lucide-react";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Badge, Register, RegisterRow } from "@/components/ui/card";
import { Empty } from "@/components/ui/empty";
import { SkeletonRows } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";
import { LoadError } from "@/components/ui/alert";
import { NextSteps, Prepare, useNextSteps } from "@/components/Career";

export function Jobs() {
  const { t, i18n } = useTranslation();
  const { data, loading, error, reload } = useApi(() => api.jobs(), []);
  const { next, locked } = useNextSteps();
  // Mahalliy holat FAQAT shu sessiyadagi bosishlar uchun. "Ariza
  // berilgan" haqiqati SERVERDAN keladi (`j.applied`) — aks holda sahifa
  // yangilangandan keyin tugma yana faol bo'lib, talaba bosib 409 olardi.
  const [applied, setApplied] = useState<Record<string, string>>({});
  // Tayyorgarlik paneli ochiq vakansiya (5-bosqich) — bittasi, ro'yxat uzun.
  const [prepFor, setPrepFor] = useState<string | null>(null);

  const apply = async (id: string) => {
    try {
      await api.apply(id);
      setApplied((p) => ({ ...p, [id]: "ok" }));
      // Tasdiq TOAST bilan: qator o'zgaradi, lekin uzun ro'yxatda
      // o'zgarish ko'zdan qochishi mumkin.
      toast.success(t("jobs.appliedToast"));
    } catch (e) {
      const m = errorText(e);
      setApplied((p) => ({ ...p, [id]: m }));
      toast.error(m);
    }
  };

  return (
    <div className="space-y-4">
      {/* Son sarlavha chizig'ining o'ng uchida — so'zsiz: raqamning yonida
          "ta" yozish uch tilda uch xil bo'ladi va hech narsa qo'shmaydi. */}
      <PageHeader
        title={t("jobs.title")}
        actions={
          data ? <span className="text-sm text-muted-foreground">{data.length}</span> : undefined
        }
      />
      {/* Keyingi qadamlar — eng muhim uchtasi; to'liq ro'yxat profilda. */}
      {next && <NextSteps limit={3} data={next} />}
      {loading && <SkeletonRows rows={4} />}
      {error && <LoadError error={error} onRetry={reload} />}
      {!loading && !error && (data?.length ?? 0) === 0 && (
        <Empty icon={<Briefcase />} title={t("jobs.empty")} description={t("jobs.emptyHint")} />
      )}

      {/* Registr: N ta suzuvchi karta emas, chiziq bilan ajratilgan qatorlar.
          Talaba vakansiyalarni SOLISHTIRADI — qatorlar buni osonlashtiradi,
          alohida kartalar esa har birini alohida "voqea" qilib ko'rsatadi. */}
      {data && data.length > 0 && (
        <Register>
          {data.map((j, i) => {
            const done = j.applied || applied[j.id] === "ok";
            const error = applied[j.id] && applied[j.id] !== "ok" ? applied[j.id] : null;
            return (
              <RegisterRow
                key={j.id}
                index={i}
                className="flex flex-wrap items-start gap-x-4 gap-y-2"
              >
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-semibold text-foreground">{j.title}</p>
                  <p className="mt-0.5 text-[13px] text-muted-foreground">
                    {j.company_name} — {catalogLabel(j.target_program, i18n.language)}
                  </p>
                  {j.description && (
                    <p className="mt-1.5 line-clamp-2 max-w-[68ch] text-[13px] text-foreground/80">
                      {j.description}
                    </p>
                  )}
                  {/* Talablar — spetsifikatsiya qatori: har fakt alohida,
                      nuqtalar zanjiri emas. */}
                  <p className="mt-1.5 flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted-foreground">
                    <span>GPA ≥ {j.min_gpa}</span>
                    {j.min_language_level && <span>{j.min_language_level}</span>}
                    {j.required_skills.length > 0 && <span>{j.required_skills.join(", ")}</span>}
                    {!!j.preferred_skills?.length && (
                      <span>
                        {t("jobs.preferred")}: {j.preferred_skills.join(", ")}
                      </span>
                    )}
                  </p>
                </div>
                <div className="shrink-0 text-right">
                  {done ? (
                    <Badge variant="success">
                      <Check />
                      {t("jobs.applied")}
                    </Badge>
                  ) : locked ? (
                    <p className="max-w-[20ch] text-xs text-muted-foreground">{t("jobs.applyAfterVerify")}</p>
                  ) : (
                    <Button size="sm" onClick={() => apply(j.id)}>
                      {t("jobs.apply")}
                    </Button>
                  )}
                  {error && <p className="mt-1 max-w-[20ch] text-xs text-destructive">{error}</p>}
                  <Button
                    size="sm"
                    variant="ghost"
                    className="mt-1"
                    onClick={() => setPrepFor(prepFor === j.id ? null : j.id)}
                  >
                    {t("career.prepare")}
                  </Button>
                </div>
                {prepFor === j.id && <Prepare jobId={j.id} />}
              </RegisterRow>
            );
          })}
        </Register>
      )}
    </div>
  );
}
