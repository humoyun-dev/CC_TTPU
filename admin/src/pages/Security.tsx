import { useTranslation } from "react-i18next";
import { PageHeader } from "@/components/AppShell";

export function Security() {
  const { t } = useTranslation();
  return <PageHeader title={t("security.title")} subtitle={t("security.subtitle")} />;
}
