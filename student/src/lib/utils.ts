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
 */
export function fmtDateTime(v: string | null | undefined, lang: string = i18n.language): string {
  if (!v) return "";
  return new Date(v).toLocaleString(lang.startsWith("en") ? "en-GB" : "ru-RU", {
    dateStyle: "short",
    timeStyle: "short",
  });
}
