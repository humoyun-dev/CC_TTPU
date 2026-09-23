import type { ComponentProps, ReactNode } from "react";
import { cn } from "@/lib/utils";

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
