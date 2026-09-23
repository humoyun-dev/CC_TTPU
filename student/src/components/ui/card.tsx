import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

/**
 * Karta — shadcn/ui tuzilmasi (Header / Title / Description / Action /
 * Content / Footer).
 *
 * Soya ATAYLAB juda past (`shadow-xs`): bu ish tizimi, kartalar suzmasligi
 * kerak. Lekin butunlay tekis ham emas — chegara va mayin soya birgalikda
 * "yuza" hissini beradi, aks holda ekran chizmaga o'xshab qoladi.
 */
export function Card({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      data-slot="card"
      className={cn(
        "flex flex-col gap-4 rounded-lg border bg-card py-4 text-card-foreground shadow-xs",
        className,
      )}
      {...props}
    />
  );
}

export function CardHeader({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      data-slot="card-header"
      className={cn(
        "@container/card-header grid auto-rows-min grid-rows-[auto_auto] items-start gap-1 px-4 has-data-[slot=card-action]:grid-cols-[1fr_auto] [.border-b]:pb-4",
        className,
      )}
      {...props}
    />
  );
}

export function CardTitle({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      data-slot="card-title"
      className={cn("text-sm font-semibold leading-none", className)}
      {...props}
    />
  );
}

export function CardDescription({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      data-slot="card-description"
      className={cn("text-[13px] text-muted-foreground", className)}
      {...props}
    />
  );
}

/** Sarlavha qatorining O'NG chetidagi amal (shadcn `card-action`). */
export function CardAction({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      data-slot="card-action"
      className={cn("col-start-2 row-span-2 row-start-1 self-start justify-self-end", className)}
      {...props}
    />
  );
}

export function CardContent({ className, ...props }: ComponentProps<"div">) {
  return <div data-slot="card-content" className={cn("px-4", className)} {...props} />;
}

export function CardFooter({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      data-slot="card-footer"
      className={cn("flex items-center px-4 [.border-t]:pt-4", className)}
      {...props}
    />
  );
}

/*
 * Registr — ro'yxat uchun BITTA karta ichidagi chiziqli qatorlar.
 *
 * Nega alohida komponent: ro'yxat elementlarini alohida kartaga solish
 * ularni "voqea"ga aylantiradi va solishtirishni qiyinlashtiradi.
 * Foydalanuvchi esa aynan solishtiradi (qaysi vakansiya, qaysi ariza).
 */
export function Register({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      data-slot="register"
      className={cn("overflow-hidden rounded-lg border bg-card shadow-xs", className)}
      {...props}
    />
  );
}

export function RegisterRow({
  className,
  index = 0,
  ...props
}: ComponentProps<"div"> & { index?: number }) {
  return (
    <div
      data-slot="register-row"
      /* Qatorlar KETMA-KET chiziladi (har biri 22 ms kechikish bilan):
         ro'yxat "paydo bo'ladi", birdan tashlanmaydi. Kechikish 8 qatordan
         keyin to'xtaydi — aks holda uzun ro'yxatning oxiri kutib qolardi. */
      style={{ animationDelay: `${Math.min(index, 8) * 22}ms` }}
      className={cn(
        "animate-row-in border-b px-4 py-3 transition-colors last:border-b-0 hover:bg-muted/60",
        className,
      )}
      {...props}
    />
  );
}

/* Eski import yo'llari buzilmasin: `Badge` ko'p sahifada shu fayldan
   olinadi, lekin shadcn'da u alohida faylda turadi. */
export { Badge, badgeVariants } from "./badge";
