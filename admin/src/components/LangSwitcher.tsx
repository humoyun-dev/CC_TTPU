import { useTranslation } from "react-i18next";
import { setLang } from "@/i18n";
import { api, token } from "@/lib/api";
import { cn } from "@/lib/utils";

const LANGS = ["uz", "ru", "en"] as const;

/**
 * Til tanlagich — segmentli boshqaruv.
 *
 * Faol segment ostida SURILADIGAN ko'rsatkich bor: til almashganda u
 * yangi joyga siljiydi, ya'ni o'zgarish ko'rinadi. Ilgari faqat fon
 * rangi almashardi va bu sezilmasdi.
 *
 * `tone="dark"` to'q ko'k fonda (xodim konsoli, kirish ekrani).
 */
export function LangSwitcher({ tone = "light" }: { tone?: "light" | "dark" }) {
  const { i18n } = useTranslation();
  const change = (lng: string) => {
    setLang(lng);
    if (token.get()) void api.setLanguage(lng.toUpperCase()).catch(() => {});
  };
  const dark = tone === "dark";
  const index = Math.max(
    0,
    LANGS.findIndex((l) => l === i18n.language),
  );

  return (
    <div
      role="group"
      className={cn(
        "relative inline-grid w-full grid-cols-3 rounded-md p-[3px] text-[11px]",
        dark ? "bg-sidebar-accent" : "bg-muted",
      )}
    >
      {/* Surilib yuruvchi ko'rsatkich */}
      <span
        aria-hidden="true"
        className={cn(
          "absolute inset-y-[3px] left-[3px] w-[calc((100%-6px)/3)] rounded-[5px] shadow-xs transition-transform duration-200 ease-out",
          dark ? "bg-sidebar-primary" : "bg-card",
        )}
        style={{ transform: `translateX(${index * 100}%)` }}
      />
      {LANGS.map((l) => {
        const active = i18n.language === l;
        return (
          <button
            key={l}
            onClick={() => change(l)}
            aria-current={active ? "true" : undefined}
            className={cn(
              "relative z-10 rounded-[5px] py-1 font-medium transition-colors",
              active
                ? dark
                  ? "text-white"
                  : "text-foreground"
                : dark
                  ? "text-sidebar-foreground hover:text-white"
                  : "text-muted-foreground hover:text-foreground",
            )}
          >
            {l.toUpperCase()}
          </button>
        );
      })}
    </div>
  );
}
