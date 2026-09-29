import * as TooltipPrimitive from "@radix-ui/react-tooltip";
import type { ComponentProps } from "react";
import { useTranslation } from "react-i18next";
import { cn } from "@/lib/utils";

/**
 * Izoh oynasi.
 *
 * Bu ilovada ko'p atama tushuntirishga muhtoj ("SENT = provayder qabul
 * qildi, talaba o'qidi degani EMAS"). Ilgari bunday izohlar doimiy matn
 * bo'lib ekranni to'ldirardi; endi ular SO'RALGANDA chiqadi.
 */
export const TooltipProvider = TooltipPrimitive.Provider;
export const Tooltip = TooltipPrimitive.Root;
export const TooltipTrigger = TooltipPrimitive.Trigger;

export function TooltipContent({
  className,
  sideOffset = 4,
  children,
  ...props
}: ComponentProps<typeof TooltipPrimitive.Content>) {
  return (
    <TooltipPrimitive.Portal>
      <TooltipPrimitive.Content
        data-slot="tooltip-content"
        sideOffset={sideOffset}
        className={cn(
          "z-50 w-fit max-w-72 origin-(--radix-tooltip-content-transform-origin) text-balance rounded-md bg-brand-900 px-2.5 py-1.5 text-xs text-white shadow-md",
          "animate-in fade-in-0 zoom-in-95 data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=closed]:zoom-out-95",
          "data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2 data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2",
          className,
        )}
        {...props}
      >
        {children}
        <TooltipPrimitive.Arrow className="z-50 size-2.5 translate-y-[calc(-50%_-_2px)] rotate-45 rounded-[2px] fill-brand-900" />
      </TooltipPrimitive.Content>
    </TooltipPrimitive.Portal>
  );
}

/** Bitta belgidan iborat izoh — matn yonidagi "?" tugmasi. */
export function InfoTip({ children }: { children: React.ReactNode }) {
  const { t } = useTranslation();
  return (
    <Tooltip>
      {/* Ekran o'quvchi "?" ni emas, tugma vazifasini eshitsin. */}
      <TooltipTrigger
        type="button"
        aria-label={t("common.moreInfo")}
        className="inline-grid size-4 place-items-center rounded-full border border-border text-[10px] font-semibold text-muted-foreground transition-colors hover:border-primary hover:text-primary"
      >
        ?
      </TooltipTrigger>
      <TooltipContent>{children}</TooltipContent>
    </Tooltip>
  );
}
