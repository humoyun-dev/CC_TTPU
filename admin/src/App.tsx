import { NavLink, Navigate, Route, HashRouter, Routes } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { AuthProvider, useAuth } from "@/lib/auth";
import { LangSwitcher } from "@/components/LangSwitcher";
import { Button } from "@/components/ui/button";
import { Login } from "@/pages/Login";
import { Jobs } from "@/pages/Jobs";
import { Pipeline } from "@/pages/Pipeline";
import { Candidates } from "@/pages/Candidates";
import { Review } from "@/pages/Review";

function Nav() {
  const { t } = useTranslation();
  const { logout } = useAuth();
  const items = [
    ["/pipeline", t("nav.pipeline")],
    ["/jobs", t("nav.jobs")],
    ["/review", t("nav.review")],
  ];
  return (
    <header className="sticky top-0 z-10 flex h-14 items-center gap-3 border-b bg-white px-4">
      <span className="font-semibold">TTPU · Admin</span>
      <nav className="flex flex-1 gap-1 text-sm">
        {items.map(([to, label]) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              "rounded px-2 py-1 " +
              (isActive ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-100")
            }
          >
            {label}
          </NavLink>
        ))}
      </nav>
      <LangSwitcher />
      <Button size="sm" variant="ghost" onClick={logout}>
        {t("nav.logout")}
      </Button>
    </header>
  );
}

function Shell() {
  const { me, loading } = useAuth();
  const { t } = useTranslation();
  if (loading) return <p className="p-6 text-sm text-slate-500">{t("common.loading")}</p>;
  if (!me) return <Login />;
  return (
    <>
      <Nav />
      <main>
        <Routes>
          <Route path="/pipeline" element={<Pipeline />} />
          <Route path="/jobs" element={<Jobs />} />
          <Route path="/jobs/:jobId/candidates" element={<Candidates />} />
          <Route path="/review" element={<Review />} />
          <Route path="*" element={<Navigate to="/pipeline" replace />} />
        </Routes>
      </main>
    </>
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
