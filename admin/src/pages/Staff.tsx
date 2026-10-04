import { useTranslation } from "react-i18next";
import { PageHeader } from "@/components/AppShell";

export function Staff() {
  const { t } = useTranslation();
  return <PageHeader title={t("staff.title")} subtitle={t("staff.subtitle")} />;
}
