import React, { useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { getSupabaseClient } from "./lib/supabase";
import { AnatomyPage } from "./pages/AnatomyPage";
import { AuthPage } from "./pages/AuthPage";
import { DashboardPage } from "./pages/DashboardPage";
import { ProfilePage } from "./pages/ProfilePage";
import { RecordsPage } from "./pages/RecordsPage";
import { SimulatorPage } from "./pages/SimulatorPage";
import { useLifeFormStore } from "./store/useLifeFormStore";

export const App: React.FC = () => {
  const {
    session,
    localGuestMode,
    authReady,
    setSession,
    setAuthReady,
    setOnline,
    hydrateVault,
  } = useLifeFormStore();

  useEffect(() => {
    void hydrateVault();

    const sb = getSupabaseClient();
    if (!sb) {
      setAuthReady(true);
    } else {
      sb.auth.getSession().then(({ data }) => {
        setSession(data.session ?? null);
        setAuthReady(true);
      });
      const { data: sub } = sb.auth.onAuthStateChange((_event, nextSession) => {
        setSession(nextSession ?? null);
      });
      return () => sub.subscription.unsubscribe();
    }
  }, [hydrateVault, setAuthReady, setSession]);

  useEffect(() => {
    const onOnline = () => setOnline(true);
    const onOffline = () => setOnline(false);
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    return () => {
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, [setOnline]);

  if (!authReady) {
    return (
      <div className="min-h-screen flex items-center justify-center text-sm text-[var(--lf-text-muted)]">
        Restoring LIFEFORM session…
      </div>
    );
  }

  const isAuthenticated = Boolean(session) || localGuestMode;

  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/auth"
          element={isAuthenticated ? <Navigate to="/" replace /> : <AuthPage />}
        />
        <Route
          path="/*"
          element={
            isAuthenticated ? (
              <Layout>
                <Routes>
                  <Route path="/" element={<DashboardPage />} />
                  <Route path="/anatomy" element={<AnatomyPage />} />
                  <Route path="/records" element={<RecordsPage />} />
                  <Route path="/simulator" element={<SimulatorPage />} />
                  <Route path="/profile" element={<ProfilePage />} />
                  <Route path="*" element={<Navigate to="/" replace />} />
                </Routes>
              </Layout>
            ) : (
              <Navigate to="/auth" replace />
            )
          }
        />
      </Routes>
    </BrowserRouter>
  );
};

export default App;
