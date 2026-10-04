import { useTranslation } from "react-i18next";
import { PageHeader } from "@/components/AppShell";

export function Approvals() {
  const { t } = useTranslation();
  return <PageHeader title={t("approvals.title")} subtitle={t("approvals.subtitle")} />;
}
