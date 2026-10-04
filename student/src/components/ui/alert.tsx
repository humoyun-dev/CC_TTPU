import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
import { useTranslation } from "react-i18next";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";

/**
 * Xabar bloki — xato, ogohlantirish yoki izoh.
 *
 * Xato matni ilgari shunchaki kichik qizil satr edi va ko'pincha
 * sezilmasdi. Blok esa belgisi va foni bilan ajralib turadi, lekin
 * modal emas — ish to'xtamaydi.
 */
const alertVariants = cva(
  "relative grid w-full grid-cols-[0_1fr] items-start gap-y-0.5 rounded-lg border px-4 py-3 text-sm has-[>svg]:grid-cols-[calc(var(--spacing)*4)_1fr] has-[>svg]:gap-x-3 [&>svg]:size-4 [&>svg]:translate-y-0.5",
  {
    variants: {
      variant: {
        default: "bg-card text-card-foreground",
        info: "border-brand-200 bg-brand-50 text-brand-700 [&>svg]:text-brand-600",
        warning: "border-warning/30 bg-warning/5 text-warning [&>svg]:text-warning",
        destructive:
          "border-destructive/30 bg-destructive/5 text-destructive [&>svg]:text-destructive",
        success: "border-success/30 bg-success/5 text-success [&>svg]:text-success",
      },
    },
    defaultVariants: { variant: "default" },
  },
);

export function Alert({
  className,
  variant,
  ...props
}: ComponentProps<"div"> & VariantProps<typeof alertVariants>) {
  return (
    <div
      data-slot="alert"
      role="alert"
      className={cn(alertVariants({ variant }), className)}
      {...props}
    />
  );
}

export function AlertTitle({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      data-slot="alert-title"
      className={cn("col-start-2 line-clamp-1 min-h-4 font-medium tracking-tight", className)}
      {...props}
    />
  );
}

export function AlertDescription({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      data-slot="alert-description"
      className={cn(
        "col-start-2 grid justify-items-start gap-1 text-[13px] opacity-90 [&_p]:leading-relaxed",
        className,
      )}
      {...props}
    />
  );
}

/**
 * Yuklash xatosi — bo'sh holat O'RNIGA, "Qayta urinish" bilan. Ilgari
 * `useApi` xatosi e'tiborsiz qolardi: talaba "vakansiya yo'q" deb o'ylar
 * yoki ro'yxat (yo'nalishlar) abadiy o'chiq turardi (St2).
 */
export function LoadError({ error, onRetry }: { error: string; onRetry: () => void }) {
  const { t } = useTranslation();
  return (
    <Alert variant="destructive">
      <AlertDescription>
        <p>{error}</p>
        <Button size="sm" variant="outline" onClick={onRetry}>
          {t("common.retry")}
        </Button>
      </AlertDescription>
    </Alert>
  );
}
