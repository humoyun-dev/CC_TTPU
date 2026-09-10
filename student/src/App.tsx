import { NavLink, Navigate, Route, HashRouter, Routes } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { AuthProvider, useAuth } from "@/lib/auth";
import { LangSwitcher } from "@/components/LangSwitcher";
import { Button } from "@/components/ui/button";
import { Login } from "@/pages/Login";
import { Onboarding } from "@/pages/Onboarding";
import { Profile } from "@/pages/Profile";
import { Documents } from "@/pages/Documents";
import { Jobs } from "@/pages/Jobs";
import { Applications } from "@/pages/Applications";
import { Assistant } from "@/pages/Assistant";

function Nav() {
  const { t } = useTranslation();
  const { logout } = useAuth();
  const items = [
    ["/jobs", t("nav.jobs")],
    ["/applications", t("nav.applications")],
    ["/documents", t("nav.documents")],
    ["/profile", t("nav.profile")],
    ["/assistant", t("nav.assistant")],
  ];
  return (
    <header className="sticky top-0 z-10 flex h-14 items-center gap-3 border-b bg-white px-4">
      <span className="font-semibold">TTPU</span>
      <nav className="flex flex-1 gap-1 overflow-x-auto text-sm">
        {items.map(([to, label]) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              "whitespace-nowrap rounded px-2 py-1 " +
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
  if (!me.has_student_profile) return <Onboarding />;

  return (
    <>
      <Nav />
      <main>
        <Routes>
          <Route path="/jobs" element={<Jobs />} />
          <Route path="/applications" element={<Applications />} />
          <Route path="/documents" element={<Documents />} />
          <Route path="/profile" element={<Profile />} />
          <Route path="/assistant" element={<Assistant />} />
          <Route path="*" element={<Navigate to="/jobs" replace />} />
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
