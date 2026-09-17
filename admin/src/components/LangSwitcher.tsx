import { useTranslation } from "react-i18next";
import { setLang } from "@/i18n";
import { api, token } from "@/lib/api";

export function LangSwitcher() {
  const { i18n } = useTranslation();
  const change = (lng: string) => {
    setLang(lng);
    if (token.get()) void api.setLanguage(lng.toUpperCase()).catch(() => {});
  };
  return (
    <div className="inline-flex gap-0.5 rounded-lg bg-slate-100 p-0.5 text-xs">
      {["uz", "ru", "en"].map((l) => (
        <button
          key={l}
          onClick={() => change(l)}
          className={
            "rounded-md px-2 py-1 font-medium uppercase transition-colors " +
            (i18n.language === l
              ? "bg-surface text-brand-700 shadow-sm"
              : "text-slate-500 hover:text-ink")
          }
        >
          {l}
        </button>
      ))}
    </div>
  );
}
