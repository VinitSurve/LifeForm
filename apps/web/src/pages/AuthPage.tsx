import React, { useState } from "react";
import { ShieldCheck } from "lucide-react";
import { getConfiguredAuthProvider } from "../lib/authProvider";
import { beginCognitoLoginUrl } from "../lib/cognitoAuth";
import { useLifeFormStore } from "../store/useLifeFormStore";

export const AuthPage: React.FC = () => {
  const { setLocalGuestMode } = useLifeFormStore();
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const authDesc = getConfiguredAuthProvider();

  const handleCognitoAuth = async (identityProvider: "Google" | null, screenHint?: "signup" | "login") => {
    setError(null);
    if (!authDesc.configured) {
      setError("AWS Cognito environment variables are not configured in this browser build.");
      return;
    }
    try {
      setLoading(true);
      const url = await beginCognitoLoginUrl({ identityProvider, screenHint });
      window.location.assign(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to initialize Cognito PKCE login.");
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-6 bg-[var(--lf-bg)]">
      <div className="lf-card max-w-md w-full p-8 space-y-6">
        <div className="flex items-center gap-3">
          <div className="h-12 w-12 rounded-2xl bg-[#0070C0] text-white font-bold text-2xl flex items-center justify-center shadow">
            L
          </div>
          <div>
            <h1 className="text-2xl font-bold tracking-tight">LIFEFORM</h1>
            <p className="text-xs text-[var(--lf-text-muted)]">Your Body. Your Data. Your Digital Future.</p>
          </div>
        </div>

        <p className="text-sm text-[var(--lf-text-muted)] leading-relaxed">
          Sign in to manage your personal health digital twin. Your medical PDFs, lab values, and
          personal measurements stay encrypted locally on your device.
        </p>

        {error && (
          <div className="p-3 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 text-xs text-rose-700 dark:text-rose-300">
            {error}
          </div>
        )}

        <div className="space-y-3">
          <button
            type="button"
            disabled={loading || !authDesc.configured}
            onClick={() => handleCognitoAuth("Google", "login")}
            className="w-full py-3 px-4 rounded-xl bg-[#0070C0] hover:bg-[#005ea3] disabled:opacity-50 text-white font-semibold text-sm transition-colors shadow-sm"
          >
            {loading ? "Redirecting to AWS Cognito…" : "Continue with Google (AWS Cognito)"}
          </button>

          <button
            type="button"
            disabled={loading || !authDesc.configured}
            onClick={() => handleCognitoAuth(null, "login")}
            className="w-full py-2.5 px-4 rounded-xl border border-[var(--lf-border)] hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-50 text-sm font-medium transition-colors"
          >
            Sign In or Register with Cognito Hosted UI
          </button>

          <button
            type="button"
            onClick={() => setLocalGuestMode(true)}
            className="w-full py-2.5 px-4 rounded-xl border border-[var(--lf-border)] hover:bg-slate-100 dark:hover:bg-slate-800 text-sm font-medium transition-colors"
          >
            Use Local Encrypted Vault (Offline-First)
          </button>
        </div>

        <div className="pt-4 border-t border-[var(--lf-border)] flex items-start gap-2.5 text-xs text-[var(--lf-text-muted)]">
          <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
          <span>
            Privacy before convenience: AWS Cognito handles OAuth 2.0 PKCE identity only; sensitive health
            documents stay encrypted with Web Crypto AES-256-GCM inside IndexedDB.
          </span>
        </div>
      </div>
    </div>
  );
};
