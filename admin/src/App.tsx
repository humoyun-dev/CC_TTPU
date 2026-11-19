import { lazy, Suspense, type ComponentType } from "react";
import { Navigate, Route, HashRouter, Routes, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { AuthProvider, useAuth } from "@/lib/auth";
import { AppShell, useNavItems } from "@/components/AppShell";
import { Login } from "@/pages/Login";
import { SetPassword } from "@/pages/SetPassword";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";

/*
 * Sahifalar KERAK BO'LGANDA yuklanadi (0025): ilgari butun panel bitta 1.3 MB
 * faylda edi — login sahifasi ham diagramma kutubxonasini yuklardi. Kirish
 * va parol o'rnatish sahifalari darhol (tizimga kirmagan odam ko'radi).
 */
const page = <K extends string, P = object>(load: () => Promise<Record<K, ComponentType<P>>>, name: K) =>
  lazy(() => load().then((m) => ({ default: m[name] })));
const Employers = page<"Employers", { tab: "jobs" | "companies" }>(
  () => import("@/pages/Employers"),
  "Employers",
);
const Workbench = page(() => import("@/pages/Workbench"), "Workbench");
const Candidates = page(() => import("@/pages/Candidates"), "Candidates");
const Review = page(() => import("@/pages/Review"), "Review");
const Requests = page<"Requests", { scope?: "employment" | "practice" }>(
  () => import("@/pages/Requests"),
  "Requests",
);
const Catalog = page(() => import("@/pages/Catalog"), "Catalog");
const Lists = page(() => import("@/pages/Lists"), "Lists");
const Registrations = page(() => import("@/pages/Registrations"), "Registrations");
const Students = page<"Students", { scope?: "active" | "alumni" }>(
  () => import("@/pages/Students"),
  "Students",
);
const StudentProfile = page(() => import("@/pages/StudentProfile"), "StudentProfile");
const Reports = page(() => import("@/pages/Reports"), "Reports");
const Followups = page(() => import("@/pages/Followups"), "Followups");
const Ops = page(() => import("@/pages/Ops"), "Ops");
const Notifications = page(() => import("@/pages/Notifications"), "Notifications");
const Approvals = page(() => import("@/pages/Approvals"), "Approvals");
const Staff = page(() => import("@/pages/Staff"), "Staff");
const Security = page(() => import("@/pages/Security"), "Security");
const Audit = page(() => import("@/pages/Audit"), "Audit");
const Knowledge = page(() => import("@/pages/Knowledge"), "Knowledge");
const Registry = page(() => import("@/pages/Registry"), "Registry");
const Practice = page(() => import("@/pages/Practice"), "Practice");

function Shell() {
  const { me, loading, logout } = useAuth();
  const { t } = useTranslation();
  const items = useNavItems();

  // Yuklanish — matn emas, SKELET (talaba ilovasi bilan bir xil naqsh).
  if (loading)
    return (
      <div className="mx-auto w-full max-w-6xl space-y-4 p-6">
        <SkeletonRows rows={6} />
      </div>
    );
  if (!me)
    return (
      <Routes>
        {/* Texnik admin bergan bir martalik havola (0025) — kirishsiz ochiladi. */}
        <Route path="/set-password" element={<SetPassword />} />
        <Route path="*" element={<Login />} />
      </Routes>
    );

  // Backend har bir /admin/* yo'lini ruxsat matritsasi bilan qo'riqlaydi, lekin
  // UI buni tekshirmasa talaba krediti bilan bo'sh "boshqaruv paneli" ochilib,
  // hamma so'rov 403 bo'lardi — chalkash va noto'g'ri signal.
  //
  // Eshik ROL bo'yicha emas, RUXSAT bo'yicha: ilgari bu yerda officer/admin
  // qo'lda sanalgan va `CATALOG_WRITE` huquqi bor `DEPARTMENT_HEAD` tizimga
  // umuman kira olmasdi (matritsa huquq bergan, UI eshikni yopgan). Talabada
  // ro'yxat bo'sh bo'ladi, ya'ni u avvalgidek kiritilmaydi.
  if (!me.permissions.length) {
    return (
      <div className="grid min-h-dvh place-items-center bg-brand-900 px-4">
        <div className="max-w-sm rounded-lg border bg-card p-6 text-center shadow-lg">
          <p className="text-sm">{t("login.notStaff")}</p>
          <Button variant="outline" size="sm" className="mt-4" onClick={logout}>
            {t("nav.logout")}
          </Button>
        </div>
      </div>
    );
  }

  const home = items[0]?.to ?? "/catalog";

  return (
    <AppShell>
      <RouteTransition>
      <Suspense fallback={<SkeletonRows rows={6} />}>
      <Routes>
        <Route path="/workbench" element={<Workbench />} />
        <Route path="/jobs" element={<Employers tab="jobs" />} />
        <Route path="/jobs/:jobId/candidates" element={<Candidates />} />
        <Route path="/companies" element={<Employers tab="companies" />} />
        <Route path="/lists" element={<Lists />} />
        <Route path="/reports" element={<Reports />} />
        <Route path="/followups" element={<Followups />} />
        <Route path="/ops" element={<Ops />} />
        <Route path="/notifications" element={<Notifications />} />
        <Route path="/catalog" element={<Catalog />} />
        <Route path="/requests" element={<Requests key="employment" scope="employment" />} />
        <Route path="/practice-requests" element={<Requests key="practice" scope="practice" />} />
        <Route path="/registrations" element={<Registrations />} />
        <Route path="/students" element={<Students key="active" scope="active" />} />
        <Route path="/alumni" element={<Students key="alumni" scope="alumni" />} />
        <Route path="/students/:studentId" element={<StudentProfile />} />
        <Route path="/registry" element={<Registry />} />
        <Route path="/practice" element={<Practice />} />
        <Route path="/review" element={<Review />} />
        <Route path="/approvals" element={<Approvals />} />
        <Route path="/staff" element={<Staff />} />
        <Route path="/audit" element={<Audit />} />
        <Route path="/knowledge" element={<Knowledge />} />
        {/* Xavfsizlik (2FA, parol) — har xodimniki; menyuda emas, akkaunt menyusida. */}
        <Route path="/security" element={<Security />} />
        {/* Standart yo'l — birinchi KO'RINADIGAN band. Qattiq `/pipeline`
            qoldirilsa, texnik adminda (`REPORT_READ` yo'q) panel bo'sh 403
            ekran bilan ochilardi. */}
        <Route path="*" element={<Navigate to={home} replace />} />
      </Routes>
      </Suspense>
      </RouteTransition>
    </AppShell>
  );
}

/**
 * Marshrut almashganda mazmun yumshoq kiradi (talaba ilovasi bilan bir xil).
 * `key` — yo'lning o'zi, ya'ni animatsiya har o'tishda qaytadan ishlaydi.
 */
function RouteTransition({ children }: { children: React.ReactNode }) {
  const { pathname } = useLocation();
  return (
    <div key={pathname} className="animate-page-in">
      {children}
    </div>
  );
}

export default function App() {
  return (
    <HashRouter>
      <AuthProvider>
        <TooltipProvider delayDuration={250}>
          <Shell />
          <Toaster />
        </TooltipProvider>
      </AuthProvider>
    </HashRouter>
  );
}
