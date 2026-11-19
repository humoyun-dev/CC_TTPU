import type { TFunction } from "i18next";

/**
 * Kurs yorlig'i — admin'ning hamma joyida bir xil (0023): "3-kurs", "Bitirgan".
 * Kurs serverda HISOBLANADI (1-kursni boshlagan o'quv yilidan), shuning uchun
 * bu yerda faqat ko'rinish: 5 = bitirgan, null = noma'lum.
 */
export function courseLabel(t: TFunction, course: number | string | null | undefined): string {
  if (course == null || course === "" || course === "—") return t("students.courseUnknown");
  const n = Number(course);
  if (n >= 5) return t("students.course.GRADUATED");
  return n >= 1 ? t(`students.course.${n}`) : t("students.courseUnknown");
}

/** O'quv yili 1-sentabrda boshlanadi (backend `core/academic.py` bilan bir xil). */
export function academicYearStart(now: Date = new Date()): number {
  return now.getMonth() >= 8 ? now.getFullYear() : now.getFullYear() - 1;
}

/** "2009 - 2010" (boshlanish yili bo'yicha). */
export function academicYearLabel(start: number): string {
  return `${start} - ${start + 1}`;
}

/**
 * Bitirgan o'quv yillari, YANGISI birinchi: oxirgi tugagan yildan 2009 - 2010 gacha.
 * Qiymat — bitiruv yili (`graduation_year` = boshlanish + 1): ro'yxat filtri shu bilan ishlaydi.
 */
export const FIRST_GRADUATION_START = 2009;
export function graduationYearOptions(now: Date = new Date()): { value: string; label: string }[] {
  const out: { value: string; label: string }[] = [];
  for (let start = academicYearStart(now) - 1; start >= FIRST_GRADUATION_START; start--) {
    out.push({ value: String(start + 1), label: academicYearLabel(start) });
  }
  return out;
}
