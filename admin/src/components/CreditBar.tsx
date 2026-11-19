import { useTranslation } from "react-i18next";
import { Progress } from "@/components/ui/progress";

/** Dekan varag'idagi progress chizig'i: 0% — 70% — 100%, ostida kredit. */
const MILESTONE = 70;

type Props = {
  /** Bajarilgan ulush, 0–100. */
  pct: number;
  creditsEarned: number;
  creditsTotal: number;
  /** Katta ko'rinish: 0% / 70% / 100% yozuvlari ham chiqadi (jadvalda yashirin). */
  labels?: boolean;
};

export function CreditBar({ pct, creditsEarned, creditsTotal, labels = false }: Props) {
  const { t } = useTranslation();
  const value = Math.max(0, Math.min(100, pct));
  return (
    <div>
      <div className="relative">
        <Progress value={value} className="h-1.5" />
        {/* 70% belgisi: chiziq ustida ingichka tik. */}
        <span
          aria-hidden
          className="absolute -top-0.5 h-2.5 w-px bg-foreground/40"
          style={{ left: `${MILESTONE}%` }}
        />
      </div>
      {labels && (
        <div className="relative mt-1 h-3 text-[10px] leading-3 text-muted-foreground" aria-hidden>
          <span className="absolute left-0">0%</span>
          <span className="absolute -translate-x-1/2" style={{ left: `${MILESTONE}%` }}>
            {MILESTONE}%
          </span>
          <span className="absolute right-0">100%</span>
        </div>
      )}
      <span className="mt-1 block text-xs tabular-nums text-muted-foreground">
        {t("practice.credits", { done: creditsEarned, total: creditsTotal })} · {Math.round(value)}%
      </span>
    </div>
  );
}
