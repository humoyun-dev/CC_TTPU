import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

/**
 * Yuklanish skeleti — "Yuklanmoqda..." matni o'rniga.
 *
 * Nega: matn sahifa TUZILMASINI ko'rsatmaydi, ya'ni ma'lumot kelganda
 * layout sakraydi. Skelet esa kelajakdagi shaklni egallab turadi.
 */
export function Skeleton({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      data-slot="skeleton"
      className={cn("animate-pulse rounded-md bg-muted", className)}
      {...props}
    />
  );
}

/** Registr uchun tayyor skelet: sarlavha + n qator. */
export function SkeletonRows({ rows = 4 }: { rows?: number }) {
  return (
    <div className="overflow-hidden rounded-lg border bg-card shadow-xs">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="flex items-center gap-4 border-b px-4 py-3.5 last:border-b-0">
          <div className="flex-1 space-y-2">
            <Skeleton className="h-3.5 w-48" />
            <Skeleton className="h-3 w-72" />
          </div>
          <Skeleton className="h-8 w-24" />
        </div>
      ))}
    </div>
  );
}
