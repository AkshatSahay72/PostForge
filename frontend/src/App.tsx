import React from "react";
import { BrowserRouter, NavLink, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./auth";
import { BrandPage } from "./pages/BrandPage";
import { DashboardPage } from "./pages/DashboardPage";
import { GrowthPage } from "./pages/GrowthPage";
import { LoginPage } from "./pages/LoginPage";
import { NewPostPage } from "./pages/NewPostPage";
import { OnboardingPage } from "./pages/OnboardingPage";
import { PhotosPage } from "./pages/PhotosPage";
import { PostEditorPage } from "./pages/PostEditorPage";
import { TemplatesPage } from "./pages/TemplatesPage";

function ProtectedLayout({ children }: { children: React.ReactNode }) {
  const { user, loading, logout } = useAuth();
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
      <nav className="nav-links">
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
      <main>{children}</main>
    </div>
  );
}

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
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
