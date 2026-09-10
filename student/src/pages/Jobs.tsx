import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function Jobs() {
  const { t } = useTranslation();
  const { data, loading } = useApi(() => api.jobs(), []);
  const [applied, setApplied] = useState<Record<string, string>>({});

  const apply = async (id: string) => {
    try {
      await api.apply(id);
      setApplied((p) => ({ ...p, [id]: "ok" }));
    } catch (e) {
      setApplied((p) => ({ ...p, [id]: e instanceof ApiError ? e.message : "error" }));
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-3 px-4 py-6">
      <h2 className="text-lg font-semibold">{t("jobs.title")}</h2>
      {loading && <p className="text-sm text-slate-500">{t("common.loading")}</p>}
      {!loading && (data?.length ?? 0) === 0 && (
        <p className="text-sm text-slate-400">{t("jobs.empty")}</p>
      )}
      {data?.map((j) => (
        <Card key={j.id}>
          <CardHeader>
            <CardTitle>{j.title}</CardTitle>
            <p className="text-sm text-slate-500">
              {j.company_name} · {j.target_department}
            </p>
          </CardHeader>
          <CardContent className="space-y-2">
            <p className="text-sm text-slate-700">{j.description}</p>
            <p className="text-xs text-slate-500">
              {t("jobs.minGpa")}: {j.min_gpa}
              {j.min_language_level ? ` · ${j.min_language_level}` : ""}
              {j.required_skills.length ? ` · ${j.required_skills.join(", ")}` : ""}
            </p>
            <Button
              size="sm"
              disabled={applied[j.id] === "ok"}
              onClick={() => apply(j.id)}
            >
              {applied[j.id] === "ok" ? t("jobs.applied") : t("jobs.apply")}
            </Button>
            {applied[j.id] && applied[j.id] !== "ok" && (
              <span className="ml-2 text-xs text-red-600">{applied[j.id]}</span>
            )}
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
