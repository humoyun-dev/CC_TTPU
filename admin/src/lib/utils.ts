import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/**
 * Sana — uz/ru: `12.05.2003`, en: `12/05/2003`. ISO `2003-05-12` foydalanuvchiga
 * begona ko'rinardi (`toLocaleDateString("uz")` aynan shuni beradi).
 * Faqat-sana qatori QO'LDA bo'linadi: `new Date("2003-05-12")` UTC yarim tuni,
 * manfiy vaqt zonasida bir kun oldinga siljirdi.
 */
export function fmtDate(v: string | null | undefined, lang: string): string {
  if (!v) return "";
  const en = lang.startsWith("en");
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(v);
  if (m) return en ? `${m[3]}/${m[2]}/${m[1]}` : `${m[3]}.${m[2]}.${m[1]}`;
  return new Date(v).toLocaleDateString(en ? "en-GB" : "ru-RU");
}
