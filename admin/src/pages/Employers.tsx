import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { PageHeader } from "@/components/AppShell";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Jobs } from "@/pages/Jobs";
import { Companies } from "@/pages/Companies";

/**
 * Korxonalar va vakansiyalar — bitta bo'lim, ikki tab. Har tabning o'z manzili bor
 * (`/jobs`, `/companies`): eski havolalar va menyudagi son belgisi ishlayveradi,
 * tab almashtirish esa shunchaki shu manzillar o'rtasida o'tadi.
 */
export function Employers({ tab }: { tab: "jobs" | "companies" }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  return (
    <div className="space-y-4">
      <PageHeader title={t("employers.title")} subtitle={t("employers.subtitle")} />
      <Tabs value={tab} onValueChange={(v) => navigate(v === "jobs" ? "/jobs" : "/companies")}>
        <TabsList>
          <TabsTrigger value="jobs">{t("nav.jobs")}</TabsTrigger>
          <TabsTrigger value="companies">{t("nav.companies")}</TabsTrigger>
        </TabsList>
      </Tabs>
      {tab === "jobs" ? <Jobs /> : <Companies />}
    </div>
  );
}
