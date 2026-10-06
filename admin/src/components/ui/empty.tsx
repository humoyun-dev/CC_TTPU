import type { ComponentProps, ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { cn } from "@/lib/utils";
import { LIST_LIMIT } from "@/lib/api";

/**
 * Bo'sh holat — TAKLIF, bo'shliq emas.
 *
 * Ilgari bo'sh ro'yxat bitta kulrang satr edi ("Navbat bo'sh"). U nima
 * bo'lganini aytadi, lekin nima qilish kerakligini aytmaydi.
 */
export function Empty({
  icon,
  title,
  description,
  action,
  className,
  ...props
}: ComponentProps<"div"> & {
  icon?: ReactNode;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div
      data-slot="empty"
      className={cn(
        "flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed bg-card px-6 py-12 text-center",
        className,
      )}
      {...props}
    >
      {icon && (
        <div className="mb-1 grid size-10 place-items-center rounded-full bg-muted text-muted-foreground [&_svg]:size-5">
          {icon}
        </div>
      )}
      <p className="text-sm font-medium">{title}</p>
      {description && (
        <p className="max-w-[46ch] text-[13px] text-muted-foreground">{description}</p>
      )}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

/**
 * Ro'yxat chegaraga yetdi — davomi bo'lishi mumkin (backend jami sonni
 * qaytarmaydi). Ilgari ortiqcha qatorlar indamay tushib qolardi (A3).
 */
export function ListCapNote({ count }: { count: number | undefined }) {
  const { t } = useTranslation();
  if ((count ?? 0) < LIST_LIMIT) return null;
  return <p className="text-xs text-muted-foreground">{t("common.listCapped", { n: LIST_LIMIT })}</p>;
}
