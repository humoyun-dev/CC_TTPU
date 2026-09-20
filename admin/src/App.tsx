import { Navigate, Route, HashRouter, Routes } from "react-router-dom";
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
import { Reports } from "@/pages/Reports";
import { Followups } from "@/pages/Followups";
import { Ops } from "@/pages/Ops";
import { Notifications } from "@/pages/Notifications";

function Shell() {
  const { me, loading, logout } = useAuth();
  const { t } = useTranslation();
  const items = useNavItems();

  if (loading)
    return (
      <div className="grid min-h-dvh place-items-center text-sm text-muted">
        {t("common.loading")}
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

  const home = items[0]?.to ?? "/catalog";

  return (
    <AppShell>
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
        <Route path="/review" element={<Review />} />
        {/* Standart yo'l — birinchi KO'RINADIGAN band. Qattiq `/pipeline`
            qoldirilsa, texnik adminda (`REPORT_READ` yo'q) panel bo'sh 403
            ekran bilan ochilardi. */}
        <Route path="*" element={<Navigate to={home} replace />} />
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
