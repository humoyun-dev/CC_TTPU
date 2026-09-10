import { useTranslation } from "react-i18next";
import { api } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Badge, Card, CardContent } from "@/components/ui/card";

export function Applications() {
  const { t } = useTranslation();
  const { data, loading } = useApi(() => api.applications(), []);

  return (
    <div className="mx-auto max-w-2xl space-y-3 px-4 py-6">
      <h2 className="text-lg font-semibold">{t("applications.title")}</h2>
      {loading && <p className="text-sm text-slate-500">{t("common.loading")}</p>}
      {!loading && (data?.length ?? 0) === 0 && (
        <p className="text-sm text-slate-400">{t("applications.empty")}</p>
      )}
      {data?.map((a) => (
        <Card key={a.id}>
          <CardContent className="flex items-center justify-between py-3">
            <div>
              <div className="font-medium">{a.job_title}</div>
              <div className="text-sm text-slate-500">{a.company_name}</div>
              {a.match_score != null && (
                <div className="text-xs text-slate-500">
                  {t("applications.match")}: {a.match_score}%
                </div>
              )}
            </div>
            <Badge>{a.status}</Badge>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
