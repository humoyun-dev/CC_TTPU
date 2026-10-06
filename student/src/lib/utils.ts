import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import i18n from "i18next";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/**
 * Sana va vaqt — uz/ru: `25.09.2026, 23:50`, en: `25/09/2026, 23:50`.
 * Tilsiz `toLocaleString()` BRAUZER tiliga tushardi: inglizcha Chrome'da
 * o'zbekcha sahifada `9/25/2026, 11:50:04 PM` chiqardi (jonli sinov).
 * Vaqt mintaqasi — markaz (Toshkent): suhbat vaqti server tomonda Toshkent
 * vaqti sifatida saqlanadi, brauzeri boshqa mintaqada turgan foydalanuvchiga
 * u siljigan soat bilan ko'rinardi.
 */
export function fmtDateTime(v: string | null | undefined, lang: string = i18n.language): string {
  if (!v) return "";
  return new Date(v).toLocaleString(lang.startsWith("en") ? "en-GB" : "ru-RU", {
    dateStyle: "short",
    timeStyle: "short",
    timeZone: "Asia/Tashkent",
  });
}

/**
 * MAHALLIY sana `YYYY-MM-DD`. `toISOString().slice(0, 10)` EMAS — u UTC sanasi:
 * Toshkentda 00:00–05:00 orasida "bugun" hali UTC'da "kecha" bo'ladi va
 * bugungi hodisalar (masalan, bugun ish boshlagan talaba) oynadan tushib
 * qolardi (E2E sinovi, 2026-09-30).
 */
export function localIsoDate(d: Date = new Date()): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}
