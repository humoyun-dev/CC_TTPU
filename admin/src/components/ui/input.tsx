import { useEffect, useId, useRef, useState, type ComponentProps } from "react";
import * as LabelPrimitive from "@radix-ui/react-label";
import { cn } from "@/lib/utils";

export function Input({ className, type, ...props }: ComponentProps<"input">) {
  return (
    <input
      type={type}
      data-slot="input"
      className={cn(
        "flex h-9 w-full min-w-0 rounded-md border border-input bg-card px-3 py-1 text-sm shadow-xs outline-none transition-[color,box-shadow] selection:bg-primary selection:text-primary-foreground file:inline-flex file:h-7 file:border-0 file:bg-transparent file:text-sm file:font-medium placeholder:text-muted-foreground disabled:cursor-not-allowed disabled:opacity-50",
        "focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/25",
        "aria-invalid:border-destructive aria-invalid:ring-destructive/20",
        className,
      )}
      {...props}
    />
  );
}

export function Textarea({ className, ...props }: ComponentProps<"textarea">) {
  return (
    <textarea
      data-slot="textarea"
      className={cn(
        "flex min-h-20 w-full rounded-md border border-input bg-card px-3 py-2 text-sm shadow-xs outline-none transition-[color,box-shadow] placeholder:text-muted-foreground disabled:cursor-not-allowed disabled:opacity-50",
        "focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/25",
        "aria-invalid:border-destructive aria-invalid:ring-destructive/20",
        className,
      )}
      {...props}
    />
  );
}

/**
 * Yorliq — Radix `Label` ustida.
 *
 * Radix versiyasi `htmlFor` bo'lmasa ham bosilganda maydonni fokuslaydi
 * (o'ralgan bola orqali) va `peer-disabled` holatini to'g'ri hisobga oladi.
 */
export function Label({
  className,
  htmlFor,
  ...props
}: ComponentProps<typeof LabelPrimitive.Root>) {
  // `htmlFor` berilmagan bo'lsa yorliq KEYINGI maydonga o'zi bog'lanadi.
  //
  // Sahifalarda yorliq maydonning aka-ukasi (`<Label/><Input/>`), o'rab
  // olmaydi — Radix bu holatda bog'lamaydi: ekran o'quvchi maydon nomini
  // aytmasdi, yorliqni bosish maydonni fokuslamasdi (a11y, 48 joyda). Har
  // joyga id qo'yish o'rniga — bitta joyda: keyingi aka-uka (yoki uning
  // ichidagi birinchi) `input/select/textarea/combobox`.
  const ref = useRef<HTMLLabelElement>(null);
  const auto = useId();
  const [forId, setForId] = useState(htmlFor);
  useEffect(() => {
    if (htmlFor) {
      setForId(htmlFor);
      return;
    }
    const sel = "input:not([type=hidden]),select,textarea,button[role=combobox]";
    const next = ref.current?.nextElementSibling;
    const control = next?.matches(sel) ? next : next?.querySelector(sel);
    if (!control) return;
    if (!control.id) control.id = `lbl${auto.replace(/:/g, "")}`;
    setForId(control.id);
  }, [htmlFor, auto]);
  return (
    <LabelPrimitive.Root
      ref={ref}
      data-slot="label"
      htmlFor={forId}
      className={cn(
        "mb-1.5 flex select-none items-center gap-2 text-xs font-medium text-muted-foreground leading-none group-data-[disabled=true]:pointer-events-none group-data-[disabled=true]:opacity-50 peer-disabled:cursor-not-allowed peer-disabled:opacity-50",
        className,
      )}
      {...props}
    />
  );
}

/**
 * NATIV `<select>` — murakkab bo'lmagan joylar uchun (filtr paneli,
 * forma ichidagi oddiy tanlov).
 *
 * Radix `Select` (`./select`) klaviatura, qidiruv va maxsus ko'rinish
 * kerak bo'lganda ishlatiladi; ikkalasi ham bir xil ko'rinadi.
 */
export function NativeSelect({ className, ...props }: ComponentProps<"select">) {
  return (
    <select
      data-slot="native-select"
      className={cn(
        "flex h-9 w-full appearance-none rounded-md border border-input bg-card bg-[length:16px] bg-[right_0.5rem_center] bg-no-repeat px-3 py-1 pr-8 text-sm shadow-xs outline-none transition-[color,box-shadow] disabled:cursor-not-allowed disabled:opacity-50",
        "focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/25",
        className,
      )}
      style={{
        backgroundImage:
          "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%235a6b80' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E\")",
      }}
      {...props}
    />
  );
}

/* Sahifalar `Select` nomi bilan nativ variantni ishlatadi. */
export { NativeSelect as Select };
