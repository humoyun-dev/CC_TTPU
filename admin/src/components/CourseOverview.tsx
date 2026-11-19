import { useEffect, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { Award, Briefcase, MapPin } from "lucide-react";
import { api, type OverviewCourse } from "@/lib/api";
import { courseLabel } from "@/lib/course";
import { useApi } from "@/lib/useApi";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * Bosh sahifaning yuqori qismi (dekan varag'i, "Dashboard"): uch bo'lim — Bandlik,
 * Alumni, Amaliyot — har birida kurs bo'yicha halqa.
 *
 *   Bandlik:  1·2·3·4 kurs + bitirgan — band talabalar ulushi;
 *   Alumni:   jami bitiruvchi va ma'lumoti kiritilgani ("2300 / 2300" ko'rinishi);
 *   Amaliyot: 1·2·3·4 kurs — amaliyotni tugatganlar ulushi.
 *
 * Halqa foizi — kurs ichidagi ulush (maxraj: shu kursdagi barcha talaba). Maxraj 0
 * bo'lsa "—" (noma'lum, 0% emas): bo'sh kursni "hech kim band emas" deb o'qimaslik uchun.
 */
export function CourseOverview({ refresh = 0 }: { refresh?: number }) {
  const { t } = useTranslation();
  const { data, loading, error } = useApi(() => api.courseOverview(), [refresh]);

  if (error) return null; // bosh sahifa shu blokning xatosi bilan ishdan chiqmasin
  const pct = (n: number, of: number) => (of > 0 ? Math.round((n / of) * 100) : null);

  return (
    <section aria-labelledby="ov-title" className="space-y-3">
      <h2 id="ov-title" className="text-sm font-semibold">
        {t("ov.title")}
      </h2>
      <div className="grid gap-4 lg:grid-cols-3">
        <Block
          icon={<Briefcase />}
          title={t("ov.employment")}
          to="/students"
          note={t("ov.employmentNote")}
          loading={loading && !data}
        >
          {data && (
            <div className="flex flex-wrap gap-x-3 gap-y-4">
              {[...data.courses, data.graduated].map((c) => (
                <Ring
                  key={c.course}
                  value={pct(c.employed, c.students)}
                  label={c.course === 5 ? t("ov.graduated") : courseLabel(t, c.course)}
                  sub={t("ov.employedOf", { n: c.employed, of: c.students })}
                  aria={t("ov.employmentAria", {
                    course: c.course === 5 ? t("ov.graduated") : courseLabel(t, c.course),
                    n: c.employed,
                    of: c.students,
                  })}
                />
              ))}
            </div>
          )}
        </Block>

        <Block
          icon={<Award />}
          title={t("ov.alumni")}
          to="/alumni"
          note={t("ov.alumniNote")}
          loading={loading && !data}
        >
          {data && (
            <div>
              <p className="text-4xl font-semibold tabular-nums leading-none">
                {data.alumni.filled}
                <span className="text-xl font-normal text-muted-foreground"> / {data.alumni.total}</span>
              </p>
              <p className="mt-2 text-xs text-muted-foreground">{t("ov.alumniFilled")}</p>
              <div
                className="mt-3 h-1.5 overflow-hidden rounded-full bg-secondary"
                role="img"
                aria-label={t("ov.alumniFilled")}
              >
                <div
                  className="h-full rounded-full bg-primary transition-[width] duration-700 motion-reduce:transition-none"
                  style={{ width: `${pct(data.alumni.filled, data.alumni.total) ?? 0}%` }}
                />
              </div>
              <dl className="mt-4 grid grid-cols-2 gap-3 text-xs">
                <div>
                  <dt className="text-muted-foreground">{t("ov.alumniAccess")}</dt>
                  <dd className="text-lg font-semibold tabular-nums">{data.alumni.access}</dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">{t("ov.alumniEmployed")}</dt>
                  <dd className="text-lg font-semibold tabular-nums">{data.graduated.employed}</dd>
                </div>
              </dl>
            </div>
          )}
        </Block>

        <Block
          icon={<MapPin />}
          title={t("ov.practice")}
          to="/practice"
          note={t("ov.practiceNote")}
          loading={loading && !data}
        >
          {data && (
            <div className="flex flex-wrap gap-x-3 gap-y-4">
              {data.courses.map((c: OverviewCourse) => (
                <Ring
                  key={c.course}
                  value={pct(c.practice.completed, c.students)}
                  label={courseLabel(t, c.course)}
                  sub={t("ov.practiceOf", { n: c.practice.completed, of: c.students })}
                  aria={t("ov.practiceAria", {
                    course: courseLabel(t, c.course),
                    n: c.practice.completed,
                    of: c.students,
                  })}
                />
              ))}
            </div>
          )}
        </Block>
      </div>
    </section>
  );
}

function Block({
  icon,
  title,
  note,
  to,
  loading,
  children,
}: {
  icon: ReactNode;
  title: string;
  note: string;
  to: string;
  loading: boolean;
  children: ReactNode;
}) {
  return (
    <Card className="gap-3 px-4 py-4">
      <div className="flex items-center gap-2">
        <span className="grid size-7 place-items-center rounded-md bg-brand-50 text-brand-700 [&>svg]:size-4">
          {icon}
        </span>
        <Link to={to} className="text-sm font-semibold hover:underline">
          {title}
        </Link>
      </div>
      <p className="-mt-1 text-xs text-muted-foreground">{note}</p>
      {loading ? <Skeleton className="h-24 w-full" /> : children}
    </Card>
  );
}

/** Kichik halqa: markazda foiz, ostida kurs va "N / M". Yoy bir marta chiziladi. */
function Ring({ value, label, sub, aria }: { value: number | null; label: string; sub: string; aria: string }) {
  const r = 30;
  const len = 2 * Math.PI * r;
  const [drawn, setDrawn] = useState(0);
  useEffect(() => {
    const id = requestAnimationFrame(() => setDrawn(Math.min(value ?? 0, 100)));
    return () => cancelAnimationFrame(id);
  }, [value]);
  return (
    <div className="flex w-[4.5rem] flex-col items-center text-center" role="img" aria-label={aria}>
      <div className="relative grid size-[4.5rem] place-items-center">
        <svg viewBox="0 0 72 72" className="absolute inset-0 -rotate-90" aria-hidden="true">
          <circle cx="36" cy="36" r={r} fill="none" stroke="var(--secondary)" strokeWidth="6" />
          {!!value && (
            <circle
              cx="36"
              cy="36"
              r={r}
              fill="none"
              stroke="var(--primary)"
              strokeWidth="6"
              strokeLinecap="round"
              strokeDasharray={len}
              strokeDashoffset={len * (1 - drawn / 100)}
              className="transition-[stroke-dashoffset] duration-700 ease-out motion-reduce:transition-none"
            />
          )}
        </svg>
        <span className="text-sm font-semibold tabular-nums">{value === null ? "—" : `${value}%`}</span>
      </div>
      <span className="mt-1 text-xs font-medium leading-tight">{label}</span>
      <span className="text-[11px] tabular-nums leading-tight text-muted-foreground">{sub}</span>
    </div>
  );
}

