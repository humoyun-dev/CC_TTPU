import { useTranslation } from "react-i18next";
import { api } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

// Nomzodlik bosqichlari (0005). INTERNAL = ichki tayyorlash, talaba bilmaydi;
// SHARED = korxonaga taqdim etilgan. Terminal holatlar oxirida.
const STAGES = [
  "INTERNAL", "INVITED", "CONSENTED", "SHARED", "INTERVIEW", "OFFERED", "STARTED",
  "DECLINED", "REJECTED", "WITHDRAWN", "CANCELLED",
];

export function Pipeline() {
  const { t } = useTranslation();
  const { data, loading } = useApi(() => api.pipeline(), []);

  return (
    <div className="space-y-4">
      <PageHeader title={t("pipeline.title")} />
      {loading && <p className="text-sm text-muted">{t("common.loading")}</p>}
      {data?.map((j) => (
        <Card key={j.job_id}>
          <CardHeader>
            <CardTitle>
              {j.title} <span className="font-normal text-muted">— {j.company_name}</span>
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-3 gap-2 text-center sm:grid-cols-4 lg:grid-cols-6">
              {STAGES.map((s) => (
                <div key={s} className="rounded-lg bg-canvas p-2.5">
                  <div className="text-xl font-semibold tabular-nums text-ink">
                    {j.counts[s] ?? 0}
                  </div>
                  <div className="mt-0.5 text-[10px] font-medium uppercase tracking-wide text-muted">
                    {s}
                  </div>
                </div>
              ))}
            </div>
            <div className="mt-3 text-right text-xs text-muted">
              {t("pipeline.total")}: <span className="font-medium text-ink">{j.total}</span>
            </div>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
