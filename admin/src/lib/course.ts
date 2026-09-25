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
