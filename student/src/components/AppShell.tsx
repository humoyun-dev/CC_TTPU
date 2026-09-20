import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { useTranslation } from "react-i18next";
import type { LucideIcon } from "lucide-react";
import { Bell, Briefcase, FileCheck2, FileText, HandHelping, LogOut, Sparkles, User, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { LangSwitcher } from "@/components/LangSwitcher";

export type NavItem = { to: string; label: string; icon: LucideIcon };

export function useNavItems(): NavItem[] {
  const { t } = useTranslation();
  // O'QILMAGANLAR SONI YORLIQDA. Nishon (badge) o'rniga yorliq matni:
  // navigatsiya IKKI joyda renderlanadi (desktop rail + mobil panel), ya'ni
  // nishon uchun ikki joyni o'zgartirish kerak bo'lardi. Yorliq esa shu
  // yerda bir marta quriladi va ikkalasida ham ko'rinadi.
  //
  // Nega umuman kerak: Telegram bog'lamagan foydalanuvchi uchun ilova
  // ichidagi ro'yxat YAGONA kanal. Sonsiz u yangi xabar borligini
  // BILMAYDI va sahifani o'zi ochib ko'rishi kerak bo'lardi.
  const { data: unread } = useApi(() => api.unreadCount(), []);
  const notifLabel = unread?.unread
    ? `${t("nav.notifications")} (${unread.unread})`
    : t("nav.notifications");
  return [
    { to: "/jobs", label: t("nav.jobs"), icon: Briefcase },
    { to: "/requests", label: t("nav.requests"), icon: HandHelping },
    { to: "/applications", label: t("nav.applications"), icon: FileText },
    { to: "/notifications", label: notifLabel, icon: Bell },
    { to: "/consents", label: t("nav.consents"), icon: ShieldCheck },
    { to: "/documents", label: t("nav.documents"), icon: FileCheck2 },
    { to: "/profile", label: t("nav.profile"), icon: User },
    { to: "/assistant", label: t("nav.assistant"), icon: Sparkles },
  ];
}

function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-white p-1 shadow-sm ring-1 ring-black/5">
        <img src="/logo-mark.png" alt="TTPU" className="h-full w-full object-contain" />
      </span>
      {!compact && (
        <span className="flex flex-col leading-tight">
          <span className="text-sm font-semibold tracking-tight text-ink">TTPU</span>
          <span className="text-[11px] text-muted">Talabalar bandligi</span>
        </span>
      )}
    </div>
  );
}

const linkBase =
  "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors";

export function AppShell({ children }: { children: ReactNode }) {
  const { me, logout } = useAuth();
  const items = useNavItems();

  return (
    <div className="min-h-dvh md:grid md:grid-cols-[15rem_1fr]">
      {/* Desktop rail */}
      <aside className="sticky top-0 hidden h-dvh flex-col border-r border-t-[3px] border-line border-t-accent-500 bg-surface px-3 py-4 md:flex">
        <div className="px-2 pb-4">
          <Brand />
        </div>
        <nav className="flex flex-1 flex-col gap-1">
          {items.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                linkBase +
                (isActive
                  ? " bg-brand-600 text-white"
                  : " text-slate-600 hover:bg-slate-100 hover:text-ink")
              }
            >
              <Icon className="h-4 w-4 shrink-0" strokeWidth={2} />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-3 space-y-3 border-t border-line pt-3">
          <LangSwitcher />
          <div className="flex items-center justify-between gap-2 px-1">
            <span className="truncate text-xs text-muted" title={me?.corporate_email}>
              {me?.corporate_email}
            </span>
            <button
              onClick={logout}
              className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-slate-500 hover:bg-slate-100 hover:text-ink"
              aria-label="logout"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Mobile top bar */}
      <div className="flex flex-col">
        <header className="sticky top-0 z-20 border-b border-t-[3px] border-line border-t-accent-500 bg-surface/90 backdrop-blur md:hidden">
          <div className="flex h-14 items-center justify-between px-4">
            <Brand compact />
            <div className="flex items-center gap-2">
              <LangSwitcher />
              <button
                onClick={logout}
                className="grid h-8 w-8 place-items-center rounded-lg text-slate-500 hover:bg-slate-100"
                aria-label="logout"
              >
                <LogOut className="h-4 w-4" />
              </button>
            </div>
          </div>
          <nav className="flex gap-1 overflow-x-auto px-3 pb-2">
            {items.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                className={({ isActive }) =>
                  "flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium " +
                  (isActive
                    ? "bg-brand-600 text-white"
                    : "text-slate-600 hover:bg-slate-100")
                }
              >
                <Icon className="h-3.5 w-3.5" />
                {label}
              </NavLink>
            ))}
          </nav>
        </header>

        <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-6 md:px-8 md:py-8">
          {children}
        </main>
      </div>
    </div>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
      </div>
      {actions}
    </div>
  );
}
