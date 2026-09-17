import { useTranslation } from "react-i18next";
import { api } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Badge, Card, CardContent } from "@/components/ui/card";

export function Applications() {
  const { t } = useTranslation();
  const { data, loading } = useApi(() => api.applications(), []);

  return (
    <div className="space-y-4">
      <PageHeader title={t("applications.title")} />
      {loading && <p className="text-sm text-muted">{t("common.loading")}</p>}
      {!loading && (data?.length ?? 0) === 0 && (
        <p className="rounded-xl border border-dashed border-line bg-surface/50 p-8 text-center text-sm text-muted">
          {t("applications.empty")}
        </p>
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
