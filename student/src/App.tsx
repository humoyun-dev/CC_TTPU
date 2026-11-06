import { Navigate, Route, HashRouter, Routes, useLocation } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { AuthProvider, useAuth } from "@/lib/auth";
import { AppShell } from "@/components/AppShell";
import { Login } from "@/pages/Login";
import { Onboarding } from "@/pages/Onboarding";
import { Profile } from "@/pages/Profile";
import { Documents } from "@/pages/Documents";
import { Jobs } from "@/pages/Jobs";
import { Applications } from "@/pages/Applications";
import { Notifications } from "@/pages/Notifications";
import { Requests } from "@/pages/Requests";
import { Practice } from "@/pages/Practice";
import { Consents } from "@/pages/Consents";
import { Assistant } from "@/pages/Assistant";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Button } from "@/components/ui/button";

function Shell() {
  const { me, loading, logout } = useAuth();
  const { t } = useTranslation();

  // Yuklanish — matn emas, SKELET: kelajakdagi tuzilmani egallab turadi,
  // ya'ni ma'lumot kelganda sahifa sakramaydi.
  if (loading)
    return (
      <div className="mx-auto w-full max-w-4xl space-y-4 p-6">
        <SkeletonRows rows={5} />
      </div>
    );
  if (!me) return <Login />;
  // Rolni tekshirmasak, xodim krediti bilan kirgan odam talaba anketasiga
  // tushib, o'ziga Student profil ochib qo'yardi.
  if (me.role !== "STUDENT") {
    return (
      <div className="grid min-h-dvh place-items-center px-4">
        <div className="max-w-sm rounded-lg border bg-card p-6 text-center shadow-xs">
          <p className="text-sm">{t("login.notStudent")}</p>
          <Button variant="outline" size="sm" className="mt-4" onClick={logout}>
            {t("nav.logout")}
          </Button>
        </div>
      </div>
    );
  }
  if (!me.has_student_profile) return <Onboarding />;

  return (
    <AppShell>
      <RouteTransition>
      <Routes>
        <Route path="/jobs" element={<Jobs />} />
        <Route path="/requests" element={<Requests />} />
        <Route path="/applications" element={<Applications />} />
        <Route path="/notifications" element={<Notifications />} />
        <Route path="/practice" element={<Practice />} />
        <Route path="/consents" element={<Consents />} />
        <Route path="/documents" element={<Documents />} />
        <Route path="/profile" element={<Profile />} />
        <Route path="/assistant" element={<Assistant />} />
        <Route path="*" element={<Navigate to="/jobs" replace />} />
      </Routes>
      </RouteTransition>
    </AppShell>
  );
}

/**
 * Marshrut almashganda mazmun QAYTA chiziladi va yumshoq kiradi.
 *
 * `key` — yo'lning o'zi: React eski daraxtni tashlab yangisini quradi,
 * ya'ni animatsiya har o'tishda qaytadan ishlaydi. Bu yagona harakat
 * effekti: sahifalar orasidagi o'tish "sakrash" bo'lib qolmasin.
 * `prefers-reduced-motion` global CSS'da hurmat qilinadi.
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
        {/* `delayDuration` — izoh darhol chiqmasin: sichqoncha ekran
            bo'ylab yurganda har element ustida oyna ochilishi bezovta
            qiladi. */}
        <TooltipProvider delayDuration={250}>
          <Shell />
          <Toaster />
        </TooltipProvider>
      </AuthProvider>
    </HashRouter>
  );
}
