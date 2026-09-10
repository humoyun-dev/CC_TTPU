import { useTranslation } from "react-i18next";
import { api } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const STAGES = ["APPLIED", "SHORTLISTED", "RECOMMENDED", "ACCEPTED", "REJECTED"];

export function Pipeline() {
  const { t } = useTranslation();
  const { data, loading } = useApi(() => api.pipeline(), []);

  return (
    <div className="mx-auto max-w-5xl space-y-3 px-4 py-6">
      <h2 className="text-lg font-semibold">{t("pipeline.title")}</h2>
      {loading && <p className="text-sm text-slate-500">{t("common.loading")}</p>}
      {data?.map((j) => (
        <Card key={j.job_id}>
          <CardHeader>
            <CardTitle>
              {j.title} <span className="text-slate-400">— {j.company_name}</span>
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="grid grid-cols-5 gap-2 text-center text-sm">
              {STAGES.map((s) => (
                <div key={s} className="rounded-md bg-slate-50 p-2">
                  <div className="text-xl font-semibold">{j.counts[s] ?? 0}</div>
                  <div className="text-[10px] uppercase text-slate-500">{s}</div>
                </div>
              ))}
            </div>
            <div className="mt-2 text-right text-xs text-slate-500">
              {t("pipeline.total")}: {j.total}
            </div>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
