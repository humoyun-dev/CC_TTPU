import { useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import type { LucideIcon } from "lucide-react";
import {
  Activity,
  BarChart3,
  Bell,
  BellRing,
  Briefcase,
  Building2,
  LayoutDashboard,
  GitBranch,
  GraduationCap,
  Inbox,
  ListTree,
  LogOut,
  Menu,
  ShieldCheck,
  UserCheck,
  Users,
} from "lucide-react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { LangSwitcher } from "@/components/LangSwitcher";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Sheet, SheetContent, SheetTrigger } from "@/components/ui/sheet";
import { cn } from "@/lib/utils";

export type NavItem = {
  to: string;
  label: string;
  icon: LucideIcon;
  perm: string;
  count?: number;
};

/**
 * Navigatsiya — har bandda kerakli RUXSAT yozilgan va ro'yxat shunga qarab
 * filtrlanadi.
 *
 * `perm` qiymati o'sha sahifaning backend qo'riqchisidan olingan, taxmin
 * emas. Aks holda rahbar (`DEPARTMENT_HEAD`) menyuda "Vakansiyalar" ni
 * ko'rib, forma ochib, har saqlashda 403 olardi.
 */
export function useNavItems(): NavItem[] {
  const { t } = useTranslation();
  const { me } = useAuth();
  // O'qilmaganlar soni — yorliq matnida emas, alohida `count` maydonida
  // (nishon `NavRow` ichida bir marta chiziladi).
  const { data: unread } = useApi(() => api.unreadCount(), []);
  const items: NavItem[] = [
    // BIRINCHI: `home` shu ro'yxatning birinchi elementidan olinadi, ya'ni
    // koordinator kirgach darhol "bugungi ish" ekranini ko'radi.
    // GET /admin/workbench -> REQUEST_REVIEW (arizalar navbati bilan bir xil)
    // BOSH SAHIFA — ruxsat TALAB QILMAYDI: panel ichidagi har bo'lim o'z
    // ruxsatini alohida tekshiradi (navbat `REQUEST_REVIEW`, diagrammalar
    // `REPORT_READ`, tizim holati `AUDIT_READ`). Ilgari bu band
    // `REQUEST_REVIEW` ostida edi va rahbar bosh sahifani UMUMAN
    // ko'rmasdi — garchi unga ko'rsatadigan ma'lumot bo'lsa ham.
    { to: "/workbench", label: t("nav.dashboard"), icon: LayoutDashboard, perm: "" },
    // GET /admin/pipeline -> REPORT_READ
    { to: "/pipeline", label: t("nav.pipeline"), icon: GitBranch, perm: "REPORT_READ" },
    // GET /admin/jobs -> CANDIDATE_READ (yozish JOB_WRITE, forma ichida)
    { to: "/jobs", label: t("nav.jobs"), icon: Briefcase, perm: "CANDIDATE_READ" },
    // GET /admin/requests -> REQUEST_REVIEW YOKI STAFF_TASK_ASSIGN
    { to: "/requests", label: t("nav.requests"), icon: Inbox, perm: "REQUEST_REVIEW" },
    // GET /admin/students -> CANDIDATE_READ (ro'yxat va profil, 0022)
    { to: "/students", label: t("nav.students"), icon: GraduationCap, perm: "CANDIDATE_READ" },
    // GET /admin/registrations -> PROFILE_VERIFY (chala anketalar + qo'lda tasdiq, 0022)
    { to: "/registrations", label: t("nav.registrations"), icon: UserCheck, perm: "PROFILE_VERIFY" },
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
    {
      to: "/notifications",
      label: t("nav.notifications"),
      icon: Bell,
      perm: "",
      count: unread?.unread,
    },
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

/** Muhr to'q fonda — oq doira ichida (belgi ko'k rangda chizilgan). */
function Brand({ compact = false }: { compact?: boolean }) {
  const { t } = useTranslation();
  return (
    <div className="flex items-center gap-2.5">
      <span className="grid size-8 shrink-0 place-items-center rounded-full bg-white p-0.5">
        <img src="/logo-mark.png" alt="TTPU" className="size-full object-contain" />
      </span>
      {!compact && (
        <span className="flex flex-col justify-center border-l border-sidebar-border pl-2.5 leading-tight">
          <span className="text-[13px] font-semibold text-white">TTPU</span>
          <span className="text-[11px] text-sidebar-foreground">{t("app.brand")}</span>
        </span>
      )}
    </div>
  );
}

/** Desktop ustuni va mobil panel uchun YAGONA navigatsiya qatori. */
function NavRow({ item, onNavigate }: { item: NavItem; onNavigate?: () => void }) {
  const { to, label, icon: Icon, count } = item;
  return (
    <NavLink
      to={to}
      onClick={onNavigate}
      className={({ isActive }) =>
        cn(
          "group flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium transition-colors",
          isActive
            ? "bg-sidebar-primary text-sidebar-primary-foreground"
            : "text-sidebar-foreground hover:bg-sidebar-accent hover:text-sidebar-accent-foreground",
        )
      }
    >
      {({ isActive }) => (
        <>
          <Icon
            className={cn(
              "size-4 shrink-0 transition-transform duration-200",
              !isActive && "group-hover:scale-110",
            )}
            strokeWidth={1.75}
          />
          <span className="truncate">{label}</span>
          {count ? (
            <Badge variant="signal" className="ml-auto tabular-nums">
              {count}
            </Badge>
          ) : null}
        </>
      )}
    </NavLink>
  );
}

function AccountMenu({ email, onLogout }: { email?: string | null; onLogout: () => void }) {
  const { t } = useTranslation();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          className="h-auto w-full justify-start gap-2 px-2 py-1.5 text-left font-normal text-sidebar-foreground hover:bg-sidebar-accent hover:text-white"
        >
          <span className="grid size-6 shrink-0 place-items-center rounded-full bg-sidebar-accent text-[11px] font-semibold text-white">
            {(email ?? "?").slice(0, 1).toUpperCase()}
          </span>
          <span className="truncate text-[11px]">{email}</span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-56">
        <DropdownMenuLabel className="truncate">{email}</DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem variant="destructive" onSelect={onLogout}>
          <LogOut />
          {t("nav.logout")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const { me, logout } = useAuth();
  const items = useNavItems();
  const [menuOpen, setMenuOpen] = useState(false);
  const { pathname } = useLocation();

  return (
    <div className="min-h-dvh md:grid md:grid-cols-[16rem_1fr]">
      {/* Xodim konsoli — to'q ko'k ustun. Bu talaba portalidan AJRATADI:
          xodim ikkala ilovani ham ochadi va qayerdaligini bilishi kerak. */}
      <aside className="sticky top-0 hidden h-dvh flex-col border-r border-sidebar-border bg-sidebar px-2.5 py-3 md:flex">
        <div className="border-b border-sidebar-border px-1 pb-3">
          <Brand />
        </div>
        <nav className="flex flex-1 flex-col gap-0.5 overflow-y-auto pt-3">
          {items.map((item) => (
            <NavRow key={item.to} item={item} />
          ))}
        </nav>
        <div className="mt-3 space-y-2 border-t border-sidebar-border pt-3">
          <LangSwitcher tone="dark" />
          <AccountMenu email={me?.corporate_email} onLogout={logout} />
        </div>
      </aside>

      <div className="flex min-w-0 flex-col">
        {/* Mobil sarlavha — o'n bir band gorizontal tasmaga sig'masdi. */}
        <header className="sticky top-0 z-30 flex items-center justify-between gap-2 bg-sidebar px-3 py-2 md:hidden">
          <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
            <SheetTrigger asChild>
              <Button
                variant="ghost"
                size="icon"
                aria-label={t("nav.menu")}
                className="text-sidebar-foreground hover:bg-sidebar-accent hover:text-white"
              >
                <Menu />
              </Button>
            </SheetTrigger>
            <SheetContent side="left" className="border-sidebar-border bg-sidebar p-0">
              <div className="border-b border-sidebar-border p-4">
                <Brand />
              </div>
              <nav className="flex flex-col gap-0.5 overflow-y-auto p-2">
                {items.map((item) => (
                  <NavRow
                    key={`${item.to}-${pathname}`}
                    item={item}
                    onNavigate={() => setMenuOpen(false)}
                  />
                ))}
              </nav>
              <div className="mt-auto space-y-2 border-t border-sidebar-border p-3">
                <LangSwitcher tone="dark" />
                <AccountMenu email={me?.corporate_email} onLogout={logout} />
              </div>
            </SheetContent>
          </Sheet>
          <Brand compact />
          <Button
            variant="ghost"
            size="icon"
            onClick={logout}
            aria-label={t("nav.logout")}
            className="text-sidebar-foreground hover:bg-sidebar-accent hover:text-white"
          >
            <LogOut />
          </Button>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 md:px-8 md:py-7">
          {children}
        </main>
      </div>
    </div>
  );
}

/** Sahifa sarlavhasi — nom, tavsif va amallar, ostidan chiziq. */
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
    <div className="mb-5 flex flex-wrap items-end justify-between gap-x-4 gap-y-2 border-b pb-3">
      <div className="min-w-0">
        <h1 className="text-lg font-semibold">{title}</h1>
        {subtitle && (
          <p className="mt-0.5 max-w-[68ch] text-[13px] text-muted-foreground">{subtitle}</p>
        )}
      </div>
      {actions}
    </div>
  );
}
