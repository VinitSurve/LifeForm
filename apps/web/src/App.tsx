import React, { useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { Layout } from "./components/Layout";
import { handleCognitoCallbackUrl, restoreCognitoSession } from "./lib/cognitoAuth";
import { AnatomyPage } from "./pages/AnatomyPage";
import { AuthPage } from "./pages/AuthPage";
import { DashboardPage } from "./pages/DashboardPage";
import { ProfilePage } from "./pages/ProfilePage";
import { RecordsPage } from "./pages/RecordsPage";
import { SimulatorPage } from "./pages/SimulatorPage";
import { useLifeFormStore } from "./store/useLifeFormStore";

const CognitoCallbackHandler: React.FC = () => {
  const { setSession } = useLifeFormStore();
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    handleCognitoCallbackUrl(window.location.href)
      .then((session) => {
        setSession(session);
        navigate("/", { replace: true });
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Cognito sign-in failed.");
      });
  }, [navigate, setSession]);

  return (
    <div className="min-h-screen flex items-center justify-center p-6 bg-[var(--lf-bg)]">
      <div className="lf-card max-w-md w-full p-6 space-y-3 text-center">
        <div className="text-sm font-semibold">{error ? "Authentication Failed" : "Completing AWS Cognito Sign-In…"}</div>
        {error && <p className="text-xs text-rose-600">{error}</p>}
        {error && (
          <button
            type="button"
            onClick={() => navigate("/auth", { replace: true })}
            className="px-4 py-2 rounded-xl bg-[#0070C0] text-white text-xs font-semibold"
          >
            Back to Sign In
          </button>
        )}
      </div>
    </div>
  );
};

export const App: React.FC = () => {
  const {
    session,
    localGuestMode,
    authReady,
    setSession,
    setAuthReady,
    setOnline,
    hydrateVault,
    syncWithRemote,
    pullRemoteMetadata,
  } = useLifeFormStore();

  useEffect(() => {
    void hydrateVault();
    restoreCognitoSession()
      .then((restored) => {
        setSession(restored);
        if (restored) {
          void syncWithRemote().then(() => pullRemoteMetadata());
        }
      })
      .finally(() => {
        setAuthReady(true);
      });
  }, [hydrateVault, pullRemoteMetadata, setAuthReady, setSession, syncWithRemote]);

  useEffect(() => {
    const onOnline = () => {
      setOnline(true);
      void syncWithRemote();
    };
    const onOffline = () => setOnline(false);
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    return () => {
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, [setOnline, syncWithRemote]);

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
        <Route path="/auth/callback" element={<CognitoCallbackHandler />} />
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
