import React from "react";
import { NavLink, useNavigate } from "react-router-dom";
import {
  Activity,
  Box,
  FileText,
  FlaskConical,
  LogOut,
  Moon,
  ShieldCheck,
  Sun,
  User,
  Wifi,
  WifiOff,
} from "lucide-react";
import { useLifeFormStore } from "../store/useLifeFormStore";
import { logoutCognitoSession } from "../lib/cognitoAuth";

const NAV_ITEMS = [
  { to: "/", label: "Overview", mobileLabel: "Overview", icon: Activity },
  { to: "/anatomy", label: "3D Digital Twin", mobileLabel: "3D Twin", icon: Box },
  { to: "/records", label: "Records & Timeline", mobileLabel: "Records", icon: FileText },
  { to: "/simulator", label: "What If? Lab", mobileLabel: "What If?", icon: FlaskConical },
  { to: "/profile", label: "Profile & Privacy", mobileLabel: "Profile", icon: User },
];

export const Layout: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { theme, toggleTheme, isOnline, session, user, localGuestMode, setSession, setLocalGuestMode } =
    useLifeFormStore();
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logoutCognitoSession(session);
    setSession(null);
    setLocalGuestMode(false);
    navigate("/auth");
  };

  return (
    <div className="min-h-screen flex flex-col md:flex-row">
      {/* Desktop Sidebar */}
      <aside className="hidden md:flex md:w-64 md:flex-col border-r border-[var(--lf-border)] bg-[var(--lf-surface)] px-4 py-6">
        <div className="flex items-center gap-3 px-2 mb-8">
          <div className="h-9 w-9 rounded-xl bg-[#0070C0] flex items-center justify-center text-white font-bold text-lg shadow-sm">
            L
          </div>
          <div>
            <div className="font-semibold tracking-tight text-[var(--lf-text)]">LIFEFORM</div>
            <div className="text-[11px] text-[var(--lf-text-muted)]">Personal Health Twin</div>
          </div>
        </div>

        <nav className="flex-1 space-y-1.5" aria-label="Primary navigation">
          {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) =>
                `flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium transition-colors ${
                  isActive
                    ? "bg-[#0070C0] text-white shadow-sm"
                    : "text-[var(--lf-text-muted)] hover:bg-slate-100 dark:hover:bg-slate-800/70 hover:text-[var(--lf-text)]"
                }`
              }
            >
              <Icon className="w-4 h-4" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="pt-4 border-t border-[var(--lf-border)] space-y-3">
          <div className="flex items-center justify-between px-2 text-xs text-[var(--lf-text-muted)]">
            <span className="inline-flex items-center gap-1.5">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
              Local AES-GCM Vault
            </span>
            <span
              className="inline-flex items-center gap-1"
              title={isOnline ? "Online" : "Offline mode active"}
            >
              {isOnline ? <Wifi className="w-3.5 h-3.5 text-emerald-600" /> : <WifiOff className="w-3.5 h-3.5 text-amber-500" />}
            </span>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={toggleTheme}
              className="flex-1 flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl border border-[var(--lf-border)] text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800"
              aria-label="Toggle color theme"
            >
              {theme === "light" ? <Moon className="w-3.5 h-3.5" /> : <Sun className="w-3.5 h-3.5" />}
              <span>{theme === "light" ? "Dark" : "Light"}</span>
            </button>
            <button
              type="button"
              onClick={handleLogout}
              className="flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl border border-[var(--lf-border)] text-xs font-medium text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/30"
              aria-label="Sign out"
            >
              <LogOut className="w-3.5 h-3.5" />
            </button>
          </div>

          <div className="px-2 text-[11px] text-[var(--lf-text-muted)] truncate">
            {user?.email ?? (localGuestMode ? "Local-Only Vault Session" : "Signed out")}
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="md:hidden lf-glass sticky top-0 z-20 px-4 py-3 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="h-7 w-7 rounded-lg bg-[#0070C0] text-white font-bold text-sm flex items-center justify-center">
              L
            </div>
            <span className="font-semibold text-sm">LIFEFORM</span>
          </div>
          <div className="flex items-center gap-2">
            {!isOnline && (
              <span className="text-[11px] px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300">
                Offline
              </span>
            )}
            <button
              type="button"
              onClick={toggleTheme}
              className="p-2 rounded-lg border border-[var(--lf-border)]"
              aria-label="Toggle theme"
            >
              {theme === "light" ? <Moon className="w-4 h-4" /> : <Sun className="w-4 h-4" />}
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 md:p-8 max-w-7xl w-full mx-auto pb-24 md:pb-8">{children}</main>

        {/* Mobile Bottom Navigation */}
        <nav
          className="md:hidden fixed bottom-0 inset-x-0 z-20 lf-glass border-t border-[var(--lf-border)] flex justify-around py-2"
          aria-label="Mobile navigation"
        >
          {NAV_ITEMS.map(({ to, mobileLabel, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) =>
                `flex flex-col items-center gap-0.5 px-2 py-1 text-[10px] font-medium ${
                  isActive ? "text-[#0070C0] dark:text-[#38BDF8]" : "text-[var(--lf-text-muted)]"
                }`
              }
            >
              <Icon className="w-4 h-4" />
              <span>{mobileLabel}</span>
            </NavLink>
          ))}
        </nav>
      </div>
    </div>
  );
};
