import React, { useEffect, useState } from "react";
import { BrowserRouter, NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { subscribeWakeStatus } from "./api";
import { AuthProvider, useAuth } from "./auth";
import { initThemeListener } from "./theme";
import { BrandPage } from "./pages/BrandPage";
import { DashboardPage } from "./pages/DashboardPage";
import { GrowthPage } from "./pages/GrowthPage";
import { LoginPage } from "./pages/LoginPage";
import { NewPostPage } from "./pages/NewPostPage";
import { OnboardingPage } from "./pages/OnboardingPage";
import { PhotosPage } from "./pages/PhotosPage";
import { PostEditorPage } from "./pages/PostEditorPage";
import { TemplatesPage } from "./pages/TemplatesPage";

function WakeBanner() {
  const [waking, setWaking] = useState(false);
  useEffect(() => subscribeWakeStatus(setWaking), []);
  if (!waking) return null;
  return (
    <div
      style={{
        background: "var(--warn-bg)",
        color: "var(--warn-text)",
        borderBottom: "1px solid var(--warn-border)",
        padding: "0.55rem 1rem",
        fontSize: "0.88rem",
        fontWeight: 600,
        textAlign: "center",
      }}
    >
      Server is waking up (free tier cold start)... retrying automatically.
    </div>
  );
}

function ProtectedLayout({ children }: { children: React.ReactNode }) {
  const { user, loading, logout } = useAuth();
  const location = useLocation();
  const isPostEditor = location.pathname.startsWith("/posts/");
  if (loading) return <div className="page-container">Loading...</div>;
  if (!user) return <Navigate to="/login" replace />;

  return (
    <div className="app-shell">
      <header className="topbar">
        <span className="brand-title">PostForge • {user.shop_name}</span>
        <button className="btn btn-sm" onClick={logout}>
          Sign Out
        </button>
      </header>
      {!isPostEditor && (
        <nav className="nav-links" aria-label="Main navigation">
          <NavLink to="/" end className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}>
            Dashboard
          </NavLink>
          <NavLink to="/new" className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}>
            New Post
          </NavLink>
          <NavLink to="/growth" className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}>
            My Growth
          </NavLink>
          <NavLink to="/photos" className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}>
            Photos
          </NavLink>
          <NavLink to="/templates" className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}>
            Templates
          </NavLink>
          <NavLink to="/brand" className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}>
            Brand
          </NavLink>
          <NavLink to="/onboarding" className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}>
            Onboarding
          </NavLink>
        </nav>
      )}
      <main>{children}</main>
    </div>
  );
}

export function App() {
  useEffect(() => initThemeListener(), []);

  useEffect(() => {
    const vv = window.visualViewport;
    if (!vv) return;
    const onResize = () => {
      const open = vv.height < window.innerHeight * 0.75;
      if (open) {
        document.body.dataset.keyboardOpen = "true";
      } else {
        delete document.body.dataset.keyboardOpen;
      }
    };
    const onFocusIn = (e: FocusEvent) => {
      const el = e.target as HTMLElement | null;
      if (el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT")) {
        setTimeout(() => el.scrollIntoView({ block: "nearest", behavior: "smooth" }), 120);
      }
    };
    vv.addEventListener("resize", onResize);
    window.addEventListener("focusin", onFocusIn);
    return () => {
      vv.removeEventListener("resize", onResize);
      window.removeEventListener("focusin", onFocusIn);
    };
  }, []);

  return (
    <AuthProvider>
      <BrowserRouter>
        <WakeBanner />
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route
            path="/"
            element={
              <ProtectedLayout>
                <DashboardPage />
              </ProtectedLayout>
            }
          />
          <Route
            path="/onboarding"
            element={
              <ProtectedLayout>
                <OnboardingPage />
              </ProtectedLayout>
            }
          />
          <Route
            path="/new"
            element={
              <ProtectedLayout>
                <NewPostPage />
              </ProtectedLayout>
            }
          />
          <Route
            path="/posts/:id"
            element={
              <ProtectedLayout>
                <PostEditorPage />
              </ProtectedLayout>
            }
          />
          <Route
            path="/growth"
            element={
              <ProtectedLayout>
                <GrowthPage />
              </ProtectedLayout>
            }
          />
          <Route
            path="/photos"
            element={
              <ProtectedLayout>
                <PhotosPage />
              </ProtectedLayout>
            }
          />
          <Route
            path="/templates"
            element={
              <ProtectedLayout>
                <TemplatesPage />
              </ProtectedLayout>
            }
          />
          <Route
            path="/brand"
            element={
              <ProtectedLayout>
                <BrandPage />
              </ProtectedLayout>
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
export default App;
