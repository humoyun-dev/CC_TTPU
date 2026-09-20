import { Navigate, Route, HashRouter, Routes } from "react-router-dom";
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
import { Consents } from "@/pages/Consents";
import { Assistant } from "@/pages/Assistant";

function Shell() {
  const { me, loading, logout } = useAuth();
  const { t } = useTranslation();

  if (loading)
    return (
      <div className="grid min-h-dvh place-items-center text-sm text-muted">
        {t("common.loading")}
      </div>
    );
  if (!me) return <Login />;
  // Rolni tekshirmasak, xodim krediti bilan kirgan odam talaba anketasiga
  // tushib, o'ziga Student profil ochib qo'yardi.
  if (me.role !== "STUDENT") {
    return (
      <div className="grid min-h-dvh place-items-center px-4">
        <div className="max-w-sm rounded-xl border border-line bg-surface p-6 text-center shadow-[var(--shadow-card)]">
          <p className="text-sm text-ink">{t("login.notStudent")}</p>
          <button
            onClick={logout}
            className="mt-4 text-xs font-medium text-brand-700 hover:underline"
          >
            {t("nav.logout")}
          </button>
        </div>
      </div>
    );
  }
  if (!me.has_student_profile) return <Onboarding />;

  return (
    <AppShell>
      <Routes>
        <Route path="/jobs" element={<Jobs />} />
        <Route path="/requests" element={<Requests />} />
        <Route path="/applications" element={<Applications />} />
        <Route path="/notifications" element={<Notifications />} />
        <Route path="/consents" element={<Consents />} />
        <Route path="/documents" element={<Documents />} />
        <Route path="/profile" element={<Profile />} />
        <Route path="/assistant" element={<Assistant />} />
        <Route path="*" element={<Navigate to="/jobs" replace />} />
      </Routes>
    </AppShell>
  );
}

export default function App() {
  return (
    <HashRouter>
      <AuthProvider>
        <Shell />
      </AuthProvider>
    </HashRouter>
  );
}
