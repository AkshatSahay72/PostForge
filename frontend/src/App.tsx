import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { FolderOpen, Home, LogOut, Palette, PlusCircle, Settings, TrendingUp, User } from "lucide-react";
import React, { Suspense, lazy, useEffect, useState } from "react";
import { BrowserRouter, NavLink, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { pingHealth, subscribeWakeStatus } from "./api";
import { AuthProvider, useAuth } from "./auth";
import { TopProgressBar } from "./components/TopProgressBar";
import { LoginPage } from "./pages/LoginPage";
import { ThemeMode, getThemeMode, initThemeListener, setThemeMode } from "./theme";
import { restoreQueryCache, saveQueryCache } from "./utils/idbQueryCache";

const AboutShopPage = lazy(() => import("./pages/AboutShopPage").then((m) => ({ default: m.AboutShopPage })));
const BrandPage = lazy(() => import("./pages/BrandPage").then((m) => ({ default: m.BrandPage })));
const DashboardPage = lazy(() => import("./pages/DashboardPage").then((m) => ({ default: m.DashboardPage })));
const GrowthPage = lazy(() => import("./pages/GrowthPage").then((m) => ({ default: m.GrowthPage })));
const LibraryPage = lazy(() => import("./pages/LibraryPage").then((m) => ({ default: m.LibraryPage })));
const NewPostPage = lazy(() => import("./pages/NewPostPage").then((m) => ({ default: m.NewPostPage })));
const OnboardingPage = lazy(() => import("./pages/OnboardingPage").then((m) => ({ default: m.OnboardingPage })));
const PhotosPage = lazy(() => import("./pages/PhotosPage").then((m) => ({ default: m.PhotosPage })));
const PostEditorPage = lazy(() => import("./pages/PostEditorPage").then((m) => ({ default: m.PostEditorPage })));
const TemplatesPage = lazy(() => import("./pages/TemplatesPage").then((m) => ({ default: m.TemplatesPage })));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      gcTime: 10 * 60_000,
      refetchOnWindowFocus: false,
      retry: 1,
    },
  },
});

function WakeBanner() {
  const [waking, setWaking] = useState(false);
  useEffect(() => subscribeWakeStatus(setWaking), []);
  if (!waking) return null;
  return (
    <div
      role="status"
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
      Getting things ready... server is waking up, retrying automatically.
    </div>
  );
}

function ProfileMenu({ shopName, onLogout }: { shopName: string; onLogout: () => void }) {
  const navigate = useNavigate();
  const [themeMode, setLocalTheme] = useState<ThemeMode>(() => getThemeMode());

  const changeTheme = (mode: ThemeMode) => {
    setLocalTheme(mode);
    setThemeMode(mode);
  };

  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <button
          type="button"
          className="btn btn-icon"
          aria-label={`Profile and settings for ${shopName}`}
        >
          <User size={20} aria-hidden="true" />
        </button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content className="menu-content" align="end" sideOffset={8}>
          <DropdownMenu.Label className="menu-label">{shopName}</DropdownMenu.Label>
          <DropdownMenu.Separator className="menu-separator" />
          <DropdownMenu.Label className="menu-sublabel">Theme</DropdownMenu.Label>
          <div className="menu-theme-row">
            {(["system", "light", "dark"] as ThemeMode[]).map((m) => (
              <button
                key={m}
                type="button"
                className={`btn btn-sm ${themeMode === m ? "btn-primary" : ""}`}
                onClick={() => changeTheme(m)}
              >
                {m === "system" ? "Auto" : m === "light" ? "Light" : "Dark"}
              </button>
            ))}
          </div>
          <DropdownMenu.Separator className="menu-separator" />
          <DropdownMenu.Item className="menu-item" onSelect={() => navigate("/brand")}>
            <Palette size={16} aria-hidden="true" />
            <span>Brand &amp; Theme</span>
          </DropdownMenu.Item>
          <DropdownMenu.Item className="menu-item" onSelect={() => navigate("/onboarding")}>
            <Settings size={16} aria-hidden="true" />
            <span>Shop Profile</span>
          </DropdownMenu.Item>
          <DropdownMenu.Item className="menu-item" onSelect={() => navigate("/about-shop")}>
            <User size={16} aria-hidden="true" />
            <span>About Your Shop</span>
          </DropdownMenu.Item>
          <DropdownMenu.Separator className="menu-separator" />
          <DropdownMenu.Item className="menu-item menu-item-danger" onSelect={onLogout}>
            <LogOut size={16} aria-hidden="true" />
            <span>Sign Out</span>
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

const NAV_ITEMS = [
  { to: "/", label: "Home", icon: Home, end: true, emphasized: false },
  { to: "/new", label: "Create", icon: PlusCircle, end: false, emphasized: true },
  { to: "/growth", label: "Growth", icon: TrendingUp, end: false, emphasized: false },
  { to: "/library", label: "Library", icon: FolderOpen, end: false, emphasized: false },
];

function ProtectedLayout({ children }: { children: React.ReactNode }) {
  const { user, loading, logout } = useAuth();
  const location = useLocation();
  const isPostEditor = location.pathname.startsWith("/posts/");
  if (loading) return <div className="page-container">Loading...</div>;
  if (!user) return <Navigate to="/login" replace />;

  return (
    <div className="app-shell">
      <aside className="desktop-sidebar" aria-label="Sidebar navigation">
        <div className="sidebar-brand">
          <span className="logo-badge" aria-hidden="true">PF</span>
          <span className="sidebar-brand-name">{user.shop_name}</span>
        </div>
        <nav className="sidebar-nav">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `sidebar-link ${isActive ? "active" : ""} ${item.emphasized ? "emphasized" : ""}`
                }
              >
                <Icon size={20} aria-hidden="true" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>
      </aside>

      <div className="app-main-col">
        <header className="topbar">
          <div className="topbar-left">
            <span className="logo-badge mobile-only-badge" aria-hidden="true">PF</span>
            <span className="brand-title">{user.shop_name}</span>
          </div>
          <ProfileMenu shopName={user.shop_name} onLogout={logout} />
        </header>

        <main className="main-content">{children}</main>

        {!isPostEditor && (
          <nav className="bottom-nav" aria-label="Bottom navigation">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    `bottom-nav-item ${isActive ? "active" : ""} ${item.emphasized ? "emphasized" : ""}`
                  }
                >
                  <Icon size={20} aria-hidden="true" />
                  <span>{item.label}</span>
                </NavLink>
              );
            })}
          </nav>
        )}
      </div>
    </div>
  );
}

export function App() {
  useEffect(() => initThemeListener(), []);

  useEffect(() => {
    void pingHealth();
    void restoreQueryCache(queryClient);
    let timer: number | undefined;
    const unsub = queryClient.getQueryCache().subscribe(() => {
      if (timer) window.clearTimeout(timer);
      timer = window.setTimeout(() => void saveQueryCache(queryClient), 800);
    });
    return () => {
      unsub();
      if (timer) window.clearTimeout(timer);
    };
  }, []);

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
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <TopProgressBar />
          <WakeBanner />
          <Suspense fallback={<div className="page-container"><div className="card skeleton-card" style={{ height: 240 }} /></div>}>
            <Routes>
              <Route path="/login" element={<LoginPage />} />
              <Route path="/" element={<ProtectedLayout><DashboardPage /></ProtectedLayout>} />
              <Route path="/onboarding" element={<ProtectedLayout><OnboardingPage /></ProtectedLayout>} />
              <Route path="/about-shop" element={<ProtectedLayout><AboutShopPage /></ProtectedLayout>} />
              <Route path="/new" element={<ProtectedLayout><NewPostPage /></ProtectedLayout>} />
              <Route path="/posts/:id" element={<ProtectedLayout><PostEditorPage /></ProtectedLayout>} />
              <Route path="/growth" element={<ProtectedLayout><GrowthPage /></ProtectedLayout>} />
              <Route path="/library" element={<ProtectedLayout><LibraryPage /></ProtectedLayout>} />
              <Route path="/photos" element={<ProtectedLayout><PhotosPage /></ProtectedLayout>} />
              <Route path="/templates" element={<ProtectedLayout><TemplatesPage /></ProtectedLayout>} />
              <Route path="/brand" element={<ProtectedLayout><BrandPage /></ProtectedLayout>} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}
export default App;
