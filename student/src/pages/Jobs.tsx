import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, catalogLabel } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function Jobs() {
  const { t, i18n } = useTranslation();
  const { data, loading } = useApi(() => api.jobs(), []);
  // Mahalliy holat FAQAT shu sessiyadagi bosishlar uchun. "Ariza
  // berilgan" haqiqati SERVERDAN keladi (`j.applied`) — aks holda sahifa
  // yangilangandan keyin tugma yana faol bo'lib, talaba bosib 409 olardi.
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
    <div className="space-y-4">
      <PageHeader title={t("jobs.title")} />
      {loading && <p className="text-sm text-muted">{t("common.loading")}</p>}
      {!loading && (data?.length ?? 0) === 0 && (
        <p className="rounded-xl border border-dashed border-line bg-surface/50 p-8 text-center text-sm text-muted">
          {t("jobs.empty")}
        </p>
      )}
      {data?.map((j) => (
        <Card key={j.id}>
          <CardHeader>
            <CardTitle>{j.title}</CardTitle>
            <p className="text-sm text-slate-500">
              {j.company_name} · {catalogLabel(j.target_program, i18n.language)}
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
              disabled={j.applied || applied[j.id] === "ok"}
              onClick={() => apply(j.id)}
            >
              {j.applied || applied[j.id] === "ok"
                ? t("jobs.applied")
                : t("jobs.apply")}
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
