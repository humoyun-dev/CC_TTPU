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
    <div className="flex gap-1 text-xs">
      {["uz", "ru", "en"].map((l) => (
        <button
          key={l}
          onClick={() => change(l)}
          className={
            "rounded px-2 py-1 uppercase " +
            (i18n.language === l ? "bg-slate-900 text-white" : "bg-slate-100 text-slate-600")
          }
        >
          {l}
        </button>
      ))}
    </div>
  );
}
