import { Navigate, Route, HashRouter, Routes } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { AuthProvider, useAuth } from "@/lib/auth";
import { AppShell } from "@/components/AppShell";
import { Login } from "@/pages/Login";
import { Jobs } from "@/pages/Jobs";
import { Pipeline } from "@/pages/Pipeline";
import { Candidates } from "@/pages/Candidates";
import { Review } from "@/pages/Review";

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

  // Backend har bir /admin/* yo'lini `require_roles` bilan qo'riqlaydi, lekin UI
  // buni tekshirmasa talaba krediti bilan bo'sh "boshqaruv paneli" ochilib,
  // hamma so'rov 403 bo'lardi — chalkash va noto'g'ri signal.
  if (me.role !== "PLACEMENT_OFFICER" && me.role !== "SUPER_ADMIN") {
    return (
      <div className="grid min-h-dvh place-items-center bg-brand-900 px-4">
        <div className="max-w-sm rounded-xl border border-line bg-surface p-6 text-center">
          <p className="text-sm text-ink">{t("login.notStaff")}</p>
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

  return (
    <AppShell>
      <Routes>
        <Route path="/pipeline" element={<Pipeline />} />
        <Route path="/jobs" element={<Jobs />} />
        <Route path="/jobs/:jobId/candidates" element={<Candidates />} />
        <Route path="/review" element={<Review />} />
        <Route path="*" element={<Navigate to="/pipeline" replace />} />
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
