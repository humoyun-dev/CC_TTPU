import { Toaster as Sonner, toast } from "sonner";
import type { ComponentProps } from "react";

/**
 * Bildirishnoma (toast).
 *
 * Nega kerak: amal natijasi ("saqlandi", "rozilik so'raldi") ilgari
 * formaning ichidagi kichik matn edi — sahifa aylantirilgan bo'lsa
 * ko'rinmasdi. Toast esa ekranning bir joyida, amaldan keyin darhol
 * chiqadi va o'zi yo'qoladi.
 *
 * Uslub ilovaning tokenlaridan olinadi, sonner'ning standartidan emas.
 */
export function Toaster(props: ComponentProps<typeof Sonner>) {
  return (
    <Sonner
      position="bottom-right"
      toastOptions={{
        classNames: {
          toast:
            "group rounded-lg border border-border bg-card text-foreground shadow-lg text-sm gap-2 p-3",
          description: "text-muted-foreground text-[13px]",
          actionButton: "bg-primary text-primary-foreground rounded-md text-xs px-2 py-1",
          cancelButton: "bg-muted text-muted-foreground rounded-md text-xs px-2 py-1",
          error: "border-destructive/30 text-destructive",
          success: "border-success/30 text-success",
          warning: "border-warning/30 text-warning",
        },
      }}
      {...props}
    />
  );
}

export { toast };
