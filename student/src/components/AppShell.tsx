import { useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import type { LucideIcon } from "lucide-react";
import {
  Bell,
  Briefcase,
  FileCheck2,
  FileText,
  HandHelping,
  LogOut,
  MapPin,
  Menu,
  ShieldCheck,
  Sparkles,
  User,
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
import { Separator } from "@/components/ui/separator";
import { Sheet, SheetContent, SheetTrigger } from "@/components/ui/sheet";
import { cn } from "@/lib/utils";

export type NavItem = { to: string; label: string; icon: LucideIcon; count?: number };

export function useNavItems(): NavItem[] {
  const { t } = useTranslation();
  // O'QILMAGANLAR SONI — endi YORLIQDA emas, alohida `count` maydonida.
  //
  // Ilgari u yorliq matniga qo'shilardi ("Bildirishnomalar (3)"), chunki
  // navigatsiya ikki joyda chizilardi va nishon uchun ikkisini ham
  // o'zgartirish kerak bo'lardi. Endi ikkala joy ham BITTA `NavRow`
  // komponentini ishlatadi, ya'ni nishonni bir marta yozish yetarli.
  //
  // Nega umuman kerak: Telegram bog'lamagan foydalanuvchi uchun ilova
  // ichidagi ro'yxat YAGONA kanal — sonsiz u yangi xabar borligini bilmaydi.
  const { data: unread } = useApi(() => api.unreadCount(), []);
  // "Majburiy amaliyot" faqat norma belgilangan talabaga ko'rinadi: aks holda
  // ko'pchilikka bo'sh sahifaga havola bo'lib turardi.
  const { data: practice } = useApi(() => api.myPractice(), []);
  return [
    { to: "/jobs", label: t("nav.jobs"), icon: Briefcase },
    { to: "/requests", label: t("nav.requests"), icon: HandHelping },
    { to: "/applications", label: t("nav.applications"), icon: FileText },
    { to: "/notifications", label: t("nav.notifications"), icon: Bell, count: unread?.unread },
    ...(practice?.requirement
      ? [{ to: "/practice", label: t("nav.practice"), icon: MapPin }]
      : []),
    { to: "/consents", label: t("nav.consents"), icon: ShieldCheck },
    { to: "/documents", label: t("nav.documents"), icon: FileCheck2 },
    { to: "/profile", label: t("nav.profile"), icon: User },
    { to: "/assistant", label: t("nav.assistant"), icon: Sparkles },
  ];
}

/**
 * Belgi + yozuv, orasida TIK CHIZIQ.
 *
 * Muhr o'zi allaqachon oq fondagi doira — uni yana oq doira, soya va
 * halqa ichiga solish takror bezak edi.
 */
function Brand({ compact = false }: { compact?: boolean }) {
  const { t } = useTranslation();
  return (
    <div className="flex items-center gap-2.5">
      <img src="/logo-mark.png" alt="TTPU" className="size-8 shrink-0 object-contain" />
      {!compact && (
        <span className="flex flex-col justify-center border-l pl-2.5 leading-tight">
          <span className="text-[13px] font-semibold">TTPU</span>
          <span className="text-[11px] text-muted-foreground">{t("app.brand")}</span>
        </span>
      )}
    </div>
  );
}

/**
 * Navigatsiya qatori — desktop ustuni va mobil panel UCHALASI ham shuni
 * ishlatadi, ya'ni faol holat, nishon va animatsiya bir joyda yashaydi.
 */
function NavRow({ item, onNavigate }: { item: NavItem; onNavigate?: () => void }) {
  const { to, label, icon: Icon, count } = item;
  return (
    <NavLink
      to={to}
      onClick={onNavigate}
      className={({ isActive }) =>
        cn(
          "group relative flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium transition-colors",
          isActive
            ? "bg-primary text-primary-foreground"
            : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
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
            /* Nishon — o'qilmagan xabarlar soni. Faol qatorda oq fonda,
               aks holda signal rangida: bu "sizdan e'tibor kutilmoqda". */
            <Badge
              variant={isActive ? "outline" : "signal"}
              className={cn(
                "ml-auto tabular-nums",
                isActive && "border-primary-foreground/40 text-primary-foreground",
              )}
            >
              {count}
            </Badge>
          ) : null}
        </>
      )}
    </NavLink>
  );
}

function AccountMenu({ label, onLogout }: { label?: string | null; onLogout: () => void }) {
  const { t } = useTranslation();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          className="h-auto w-full justify-start gap-2 px-2 py-1.5 text-left font-normal"
        >
          <span className="grid size-6 shrink-0 place-items-center rounded-full bg-secondary text-[11px] font-semibold text-secondary-foreground">
            {(label ?? "?").slice(0, 1).toUpperCase()}
          </span>
          <span className="truncate text-[11px] text-muted-foreground">{label}</span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-56">
        <DropdownMenuLabel className="truncate">{label}</DropdownMenuLabel>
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
  // Marshrut o'zgarsa mobil panel o'zi yopilsin — aks holda foydalanuvchi
  // bosgan sahifa panel ORTIDA ochilib, u yopishni qo'lda izlardi.
  const { pathname } = useLocation();

  return (
    <div className="min-h-dvh md:grid md:grid-cols-[16rem_1fr]">
      {/* Desktop ustuni */}
      <aside className="sticky top-0 hidden h-dvh flex-col border-r bg-card px-2.5 py-3 md:flex">
        <div className="px-1 pb-3">
          <Brand />
        </div>
        <Separator />
        <nav className="flex flex-1 flex-col gap-0.5 pt-3">
          {items.map((item) => (
            <NavRow key={item.to} item={item} />
          ))}
        </nav>
        <Separator className="my-3" />
        <div className="space-y-2">
          <LangSwitcher />
          <AccountMenu label={me?.corporate_email ?? me?.username?.toUpperCase()} onLogout={logout} />
        </div>
      </aside>

      <div className="flex min-w-0 flex-col">
        {/* Mobil sarlavha — gorizontal tasma o'rniga yon panel.
            Sakkizta band tasmaga sig'masdi va oxirgilari yashirin qolardi. */}
        <header className="sticky top-0 z-30 flex items-center justify-between gap-2 border-b bg-card/95 px-3 py-2 backdrop-blur md:hidden">
          <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
            <SheetTrigger asChild>
              <Button variant="ghost" size="icon" aria-label={t("nav.menu")}>
                <Menu />
              </Button>
            </SheetTrigger>
            <SheetContent side="left" className="p-0">
              <div className="p-4">
                <Brand />
              </div>
              <Separator />
              <nav className="flex flex-col gap-0.5 p-2">
                {items.map((item) => (
                  <NavRow
                    key={`${item.to}-${pathname}`}
                    item={item}
                    onNavigate={() => setMenuOpen(false)}
                  />
                ))}
              </nav>
              <Separator />
              <div className="mt-auto space-y-2 p-3">
                <LangSwitcher />
                <AccountMenu label={me?.corporate_email ?? me?.username?.toUpperCase()} onLogout={logout} />
              </div>
            </SheetContent>
          </Sheet>
          <Brand compact />
          <Button variant="ghost" size="icon" onClick={logout} aria-label={t("nav.logout")}>
            <LogOut />
          </Button>
        </header>

        <main className="mx-auto w-full max-w-4xl flex-1 px-4 py-6 md:px-8 md:py-7">
          {children}
        </main>
      </div>
    </div>
  );
}

/**
 * Sahifa sarlavhasi — nom, tavsif va amallar, ostidan chiziq.
 *
 * Chiziq "bo'lim shu yerdan boshlanadi" degan tuzilmaviy ma'lumot beradi
 * va amallarni mazmundan ajratadi.
 */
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
