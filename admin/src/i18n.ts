import i18n from "i18next";
import { initReactI18next } from "react-i18next";
import { storage } from "./lib/storage";
import uz from "./locales/uz.json";
import ru from "./locales/ru.json";
import en from "./locales/en.json";

const saved = storage.get("ttpu_lang") ?? "uz";

void i18n.use(initReactI18next).init({
  resources: { uz: { translation: uz }, ru: { translation: ru }, en: { translation: en } },
  lng: saved,
  fallbackLng: "uz",
  interpolation: { escapeValue: false },
});

export function setLang(lng: string) {
  storage.set("ttpu_lang", lng);
  void i18n.changeLanguage(lng);
}

export default i18n;
