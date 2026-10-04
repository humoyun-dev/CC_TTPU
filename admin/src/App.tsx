import { Navigate, Route, HashRouter, Routes, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { AuthProvider, useAuth } from "@/lib/auth";
import { AppShell, useNavItems } from "@/components/AppShell";
import { Login } from "@/pages/Login";
import { Jobs } from "@/pages/Jobs";
import { Workbench } from "@/pages/Workbench";
import { Pipeline } from "@/pages/Pipeline";
import { Candidates } from "@/pages/Candidates";
import { Review } from "@/pages/Review";
import { Requests } from "@/pages/Requests";
import { Companies } from "@/pages/Companies";
import { Catalog } from "@/pages/Catalog";
import { Lists } from "@/pages/Lists";
import { Registrations } from "@/pages/Registrations";
import { Students } from "@/pages/Students";
import { StudentProfile } from "@/pages/StudentProfile";
import { Reports } from "@/pages/Reports";
import { Followups } from "@/pages/Followups";
import { Ops } from "@/pages/Ops";
import { Notifications } from "@/pages/Notifications";
import { Approvals } from "@/pages/Approvals";
import { Staff } from "@/pages/Staff";
import { Security } from "@/pages/Security";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";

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
  if (!me) return <Login />;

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
      <Routes>
        <Route path="/workbench" element={<Workbench />} />
        <Route path="/pipeline" element={<Pipeline />} />
        <Route path="/jobs" element={<Jobs />} />
        <Route path="/jobs/:jobId/candidates" element={<Candidates />} />
        <Route path="/companies" element={<Companies />} />
        <Route path="/lists" element={<Lists />} />
        <Route path="/reports" element={<Reports />} />
        <Route path="/followups" element={<Followups />} />
        <Route path="/ops" element={<Ops />} />
        <Route path="/notifications" element={<Notifications />} />
        <Route path="/catalog" element={<Catalog />} />
        <Route path="/requests" element={<Requests />} />
        <Route path="/registrations" element={<Registrations />} />
        <Route path="/students" element={<Students />} />
        <Route path="/students/:studentId" element={<StudentProfile />} />
        <Route path="/review" element={<Review />} />
        <Route path="/approvals" element={<Approvals />} />
        <Route path="/staff" element={<Staff />} />
        {/* Xavfsizlik (2FA, parol) — har xodimniki; menyuda emas, akkaunt menyusida. */}
        <Route path="/security" element={<Security />} />
        {/* Standart yo'l — birinchi KO'RINADIGAN band. Qattiq `/pipeline`
            qoldirilsa, texnik adminda (`REPORT_READ` yo'q) panel bo'sh 403
            ekran bilan ochilardi. */}
        <Route path="*" element={<Navigate to={home} replace />} />
      </Routes>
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
