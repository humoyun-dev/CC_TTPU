import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { useTranslation } from "react-i18next";
import type { LucideIcon } from "lucide-react";
import {
  Activity,
  BarChart3,
  ClipboardList,
  Bell, BellRing,
  Briefcase,
  Building2,
  GitBranch,
  Inbox,
  ListTree,
  LogOut,
  ShieldCheck,
  Users,
} from "lucide-react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { LangSwitcher } from "@/components/LangSwitcher";

export type NavItem = { to: string; label: string; icon: LucideIcon; perm: string };

/**
 * Navigatsiya — har bandda kerakli RUXSAT yozilgan va ro'yxat shunga qarab
 * filtrlanadi.
 *
 * `perm` qiymati o'sha sahifaning backend qo'riqchisidan olingan, taxmin
 * emas. Aks holda rahbar (`DEPARTMENT_HEAD`) menyuda "Vakansiyalar" ni
 * ko'rib, forma ochib, har saqlashda 403 olardi — `App.tsx` dagi izoh aynan
 * shu holatdan ogohlantiradi.
 */
export function useNavItems(): NavItem[] {
  const { t } = useTranslation();
  const { me } = useAuth();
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
  const items: NavItem[] = [
    // BIRINCHI: `home` shu ro'yxatning birinchi elementidan olinadi, ya'ni
    // koordinator kirgach darhol "bugungi ish" ekranini ko'radi. Ilgari
    // bosh sahifa "pipeline" edi — u holat ko'rinishi, VAZIFA ro'yxati emas.
    // GET /admin/workbench -> REQUEST_REVIEW (arizalar navbati bilan bir xil)
    { to: "/workbench", label: t("nav.workbench"), icon: ClipboardList, perm: "REQUEST_REVIEW" },
    // GET /admin/pipeline -> REPORT_READ
    { to: "/pipeline", label: t("nav.pipeline"), icon: GitBranch, perm: "REPORT_READ" },
    // GET /admin/jobs -> CANDIDATE_READ (yozish JOB_WRITE, forma ichida)
    { to: "/jobs", label: t("nav.jobs"), icon: Briefcase, perm: "CANDIDATE_READ" },
    // GET /admin/requests -> REQUEST_REVIEW YOKI STAFF_TASK_ASSIGN
    { to: "/requests", label: t("nav.requests"), icon: Inbox, perm: "REQUEST_REVIEW" },
    { to: "/companies", label: t("nav.companies"), icon: Building2, perm: "CANDIDATE_READ" },
    // GET /lists -> LIST_MANAGE (taqdim etish alohida: LIST_SHARE)
    { to: "/lists", label: t("nav.lists"), icon: Users, perm: "LIST_MANAGE" },
    // GET /admin/followups -> REQUEST_REVIEW (kuzatuv navbati, reja §11)
    { to: "/followups", label: t("nav.followups"), icon: BellRing, perm: "REQUEST_REVIEW" },
    // GET /admin/reports/* -> REPORT_READ (officer + rahbar)
    { to: "/reports", label: t("nav.reports"), icon: BarChart3, perm: "REPORT_READ" },
    // GET /admin/documents/review-queue -> DOCUMENT_REVIEW
    { to: "/review", label: t("nav.review"), icon: ShieldCheck, perm: "DOCUMENT_REVIEW" },
    // GET /admin/ops/health -> AUDIT_READ (rahbar + texnik admin)
    { to: "/ops", label: t("nav.ops"), icon: Activity, perm: "AUDIT_READ" },
    // Bildirishnomalar -> RUXSAT KERAK EMAS: har kim FAQAT o'zining
    // xabarini ko'radi (`recipient_user_id = user.id`). Ruxsat matritsasi
    // ROLLARGA tegishli, bu esa egalikка — shuning uchun `perm` bo'sh.
    { to: "/notifications", label: notifLabel, icon: Bell, perm: "" },
    // Katalog -> CATALOG_WRITE (rahbar + texnik admin)
    { to: "/catalog", label: t("nav.catalog"), icon: ListTree, perm: "CATALOG_WRITE" },
  ];
  const perms = me?.permissions ?? [];
  // BO'SH `perm` = ruxsat talab qilmaydigan band (o'z bildirishnomalari).
  const visible = items.filter((i) => !i.perm || perms.includes(i.perm));
  // Navbat bandi ikki ruxsatdan biri bilan ko'rinadi (backend `require_any_perm`).
  if (!perms.includes("REQUEST_REVIEW") && perms.includes("STAFF_TASK_ASSIGN")) {
    const queue = items.find((i) => i.to === "/requests");
    if (queue) visible.splice(Math.min(2, visible.length), 0, queue);
  }
  return visible;
}

function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-white p-1 shadow-sm">
        <img src="/logo-mark.png" alt="TTPU" className="h-full w-full object-contain" />
      </span>
      {!compact && (
        <span className="flex flex-col leading-tight">
          <span className="text-sm font-semibold tracking-tight text-white">TTPU</span>
          <span className="text-[11px] text-brand-200/70">Boshqaruv paneli</span>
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
      {/* Desktop rail — dark console */}
      <aside className="sticky top-0 hidden h-dvh flex-col border-t-[3px] border-t-accent-500 bg-brand-900 px-3 py-4 md:flex">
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
                  : " text-brand-200/70 hover:bg-brand-800 hover:text-white")
              }
            >
              <Icon className="h-4 w-4 shrink-0" strokeWidth={2} />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-3 space-y-3 border-t border-brand-800 pt-3">
          <LangSwitcher />
          <div className="flex items-center justify-between gap-2 px-1">
            <span
              className="truncate text-xs text-brand-200/70"
              title={me?.corporate_email}
            >
              {me?.corporate_email}
            </span>
            <button
              onClick={logout}
              className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-brand-200/70 hover:bg-brand-800 hover:text-white"
              aria-label="logout"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Mobile top bar */}
      <div className="flex flex-col">
        <header className="sticky top-0 z-20 border-t-[3px] border-t-accent-500 bg-brand-900 md:hidden">
          <div className="flex h-14 items-center justify-between px-4">
            <Brand compact />
            <div className="flex items-center gap-2">
              <LangSwitcher />
              <button
                onClick={logout}
                className="grid h-8 w-8 place-items-center rounded-lg text-brand-200/70 hover:bg-brand-800"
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
                    : "text-brand-200/70 hover:bg-brand-800")
                }
              >
                <Icon className="h-3.5 w-3.5" />
                {label}
              </NavLink>
            ))}
          </nav>
        </header>

        <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-6 md:px-8 md:py-8">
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
