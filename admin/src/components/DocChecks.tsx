import { useTranslation } from "react-i18next";
import type { DocChecks as Checks } from "@/lib/api";
import { Badge } from "@/components/ui/card";

/**
 * Sertifikatning to'rt holati — ALOHIDA (reja 3-bosqich): ma'lumot o'qildi,
 * shubhali belgi, xodim ko'rdi, manbadan tasdiqlandi. Bitta `status` ularni
 * aralashtirardi: AI o'qigan va rasmiy portalda tekshirilgan sertifikat bir
 * xil ko'rinardi.
 */
export function DocChecks({ checks }: { checks?: Checks | null }) {
  const { t } = useTranslation();
  if (!checks) return null;
  return (
    <span className="inline-flex flex-wrap gap-1">
      <Badge variant={checks.read ? "success" : "default"}>
        {checks.read ? "✓" : "·"} {t("checks.read")}
      </Badge>
      {checks.suspicious && <Badge variant="destructive">⚠ {t("checks.suspicious")}</Badge>}
      <Badge variant={checks.staff_reviewed ? "success" : "default"}>
        {checks.staff_reviewed ? "✓" : "·"} {t("checks.staffReviewed")}
      </Badge>
      <Badge variant={checks.source_verified ? "success" : "default"}>
        {checks.source_verified ? "✓" : "·"} {t("checks.sourceVerified")}
      </Badge>
    </span>
  );
}
