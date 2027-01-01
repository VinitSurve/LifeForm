/**
 * Amazon Cognito OAuth 2.0 Authorization Code + PKCE (S256) Web Client.
 * - Uses Web Crypto SHA-256 for code_challenge generation.
 * - Enforces single-use PKCE state, CSRF constant-time comparison, 10-min TTL, and replay rejection.
 * - Exchanges authorization codes at /oauth2/token, refreshes sessions via refresh_token,
 *   and revokes tokens via /oauth2/revoke on sign-out.
 * - Never stores health records or client secrets in Web storage.
 */

import {
  buildCognitoAuthorizeUrl,
  getConfiguredAuthProvider,
  type CognitoPublicConfig,
} from "./authProvider";

export interface AuthUser {
  id: string;
  email: string | null;
}

export interface AuthSession {
  accessToken: string;
  idToken: string;
  refreshToken: string | null;
  expiresAtEpochSec: number;
  user: AuthUser;
  /** Cognito OAuth 2.0 access token (token_use=access) sent in API Authorization headers. */
  access_token: string;
}

interface PendingPkceState {
  codeVerifier: string;
  state: string;
  createdAtMs: number;
}

interface CognitoTokenResponse {
  id_token?: string;
  access_token?: string;
  refresh_token?: string;
  expires_in?: number;
  token_type?: string;
}

const PKCE_STORAGE_KEY = "lifeform_cognito_pending_pkce_v1";
const SESSION_STORAGE_KEY = "lifeform_cognito_session_v1";
const PKCE_TTL_MS = 10 * 60 * 1000;
const consumedCodes = new Set<string>();

function toBase64Url(bytes: Uint8Array): string {
  let binary = "";
  for (let i = 0; i < bytes.byteLength; i++) {
    binary += String.fromCharCode(bytes[i]);
  }
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function randomBase64Url(byteCount: number): string {
  const bytes = crypto.getRandomValues(new Uint8Array(byteCount));
  return toBase64Url(bytes);
}

export async function computePkceS256Challenge(verifier: string): Promise<string> {
  const encoded = new TextEncoder().encode(verifier);
  const digest = await crypto.subtle.digest("SHA-256", encoded);
  return toBase64Url(new Uint8Array(digest));
}

function constantTimeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
}

export function decodeJwtClaims(token: string): Record<string, unknown> {
  const parts = token.split(".");
  if (parts.length !== 3) {
    throw new Error("Malformed JWT returned by identity provider.");
  }
  const b64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
  const padded = b64 + "=".repeat((4 - (b64.length % 4)) % 4);
  const jsonText = new TextDecoder().decode(Uint8Array.from(atob(padded), (c) => c.charCodeAt(0)));
  return JSON.parse(jsonText) as Record<string, unknown>;
}

function getSafeStorage(kind: "local" | "session"): Storage | null {
  try {
    return kind === "session" ? window.sessionStorage : window.localStorage;
  } catch {
    return null;
  }
}

export function savePersistedSession(session: AuthSession | null): void {
  const store = getSafeStorage("local");
  if (!store) return;
  if (!session) {
    store.removeItem(SESSION_STORAGE_KEY);
    return;
  }
  store.setItem(SESSION_STORAGE_KEY, JSON.stringify(session));
}

export function loadPersistedSession(): AuthSession | null {
  const store = getSafeStorage("local");
  if (!store) return null;
  const raw = store.getItem(SESSION_STORAGE_KEY);
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw) as AuthSession;
    if (!parsed?.idToken || !parsed?.accessToken || !parsed?.user?.id) {
      store.removeItem(SESSION_STORAGE_KEY);
      return null;
    }
    return parsed;
  } catch {
    store.removeItem(SESSION_STORAGE_KEY);
    return null;
  }
}

export async function beginCognitoLoginUrl(
  options?: { identityProvider?: "Google" | null; screenHint?: "signup" | "login" },
  configOverride?: CognitoPublicConfig
): Promise<string> {
  const descriptor = getConfiguredAuthProvider();
  const config = configOverride ?? descriptor.cognito;
  if (!config.clientId || !config.hostedUiDomain) {
    throw new Error("AWS Cognito environment variables are not configured in this browser build.");
  }

  const verifier = randomBase64Url(48);
  const state = randomBase64Url(24);
  const pending: PendingPkceState = {
    codeVerifier: verifier,
    state,
    createdAtMs: Date.now(),
  };
  getSafeStorage("session")?.setItem(PKCE_STORAGE_KEY, JSON.stringify(pending));
  const challenge = await computePkceS256Challenge(verifier);
  return buildCognitoAuthorizeUrl(config, challenge, state, options);
}

export async function handleCognitoCallbackUrl(
  callbackUrl: string,
  configOverride?: CognitoPublicConfig,
  fetchFn: typeof fetch = fetch,
  nowMs: () => number = () => Date.now()
): Promise<AuthSession> {
  const config = configOverride ?? getConfiguredAuthProvider().cognito;
  if (!config.clientId || !config.hostedUiDomain) {
    throw new Error("AWS Cognito client configuration missing.");
  }

  const url = new URL(callbackUrl);
  const oauthErr = url.searchParams.get("error");
  if (oauthErr) {
    getSafeStorage("session")?.removeItem(PKCE_STORAGE_KEY);
    throw new Error(url.searchParams.get("error_description") || oauthErr);
  }

  const code = (url.searchParams.get("code") || "").trim();
  const returnedState = (url.searchParams.get("state") || "").trim();
  if (!code || !returnedState) {
    getSafeStorage("session")?.removeItem(PKCE_STORAGE_KEY);
    throw new Error("OAuth callback missing code or CSRF state.");
  }
  if (consumedCodes.has(code)) {
    getSafeStorage("session")?.removeItem(PKCE_STORAGE_KEY);
    throw new Error("Rejected replayed authorization code.");
  }

  const ss = getSafeStorage("session");
  const rawPending = ss?.getItem(PKCE_STORAGE_KEY);
  ss?.removeItem(PKCE_STORAGE_KEY);
  if (!rawPending) {
    throw new Error("No pending PKCE login state found.");
  }

  const pending = JSON.parse(rawPending) as PendingPkceState;
  if (nowMs() - pending.createdAtMs > PKCE_TTL_MS) {
    throw new Error("PKCE login request expired; please try again.");
  }
  if (!constantTimeEqual(pending.state, returnedState)) {
    throw new Error("CSRF state mismatch in OAuth callback.");
  }

  consumedCodes.add(code);
  const form = new URLSearchParams({
    grant_type: "authorization_code",
    client_id: config.clientId,
    code,
    redirect_uri: config.redirectUri,
    code_verifier: pending.codeVerifier,
  });

  const resp = await fetchFn(`https://${config.hostedUiDomain}/oauth2/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: form.toString(),
  });
  if (!resp.ok) {
    throw new Error(`Cognito authorization code exchange failed (HTTP ${resp.status}).`);
  }

  const tokens = (await resp.json()) as CognitoTokenResponse;
  if (!tokens.id_token || !tokens.access_token) {
    throw new Error("Cognito token response missing id_token or access_token.");
  }

  const claims = decodeJwtClaims(tokens.id_token);
  const sub = typeof claims.sub === "string" ? claims.sub : "";
  if (!sub) {
    throw new Error("Cognito ID token missing subject claim.");
  }
  const email = typeof claims.email === "string" ? claims.email : null;
  const expiresAtEpochSec = Math.floor(nowMs() / 1000) + (tokens.expires_in ?? 3600);

  const session: AuthSession = {
    accessToken: tokens.access_token,
    idToken: tokens.id_token,
    refreshToken: tokens.refresh_token ?? null,
    expiresAtEpochSec,
    user: { id: sub, email },
    access_token: tokens.access_token,
  };
  savePersistedSession(session);
  return session;
}

export async function refreshCognitoSession(
  current: AuthSession,
  configOverride?: CognitoPublicConfig,
  fetchFn: typeof fetch = fetch,
  nowMs: () => number = () => Date.now()
): Promise<AuthSession> {
  const config = configOverride ?? getConfiguredAuthProvider().cognito;
  if (!current.refreshToken || !config.clientId || !config.hostedUiDomain) {
    throw new Error("Cannot refresh Cognito session without refresh token and client configuration.");
  }

  const form = new URLSearchParams({
    grant_type: "refresh_token",
    client_id: config.clientId,
    refresh_token: current.refreshToken,
  });

  const resp = await fetchFn(`https://${config.hostedUiDomain}/oauth2/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: form.toString(),
  });
  if (!resp.ok) {
    savePersistedSession(null);
    throw new Error(`Cognito session refresh failed (HTTP ${resp.status}).`);
  }

  const tokens = (await resp.json()) as CognitoTokenResponse;
  if (!tokens.id_token || !tokens.access_token) {
    savePersistedSession(null);
    throw new Error("Malformed Cognito refresh response.");
  }
  const claims = decodeJwtClaims(tokens.id_token);
  const sub = typeof claims.sub === "string" ? claims.sub : current.user.id;
  const email = typeof claims.email === "string" ? claims.email : current.user.email;

  const updated: AuthSession = {
    accessToken: tokens.access_token,
    idToken: tokens.id_token,
    refreshToken: tokens.refresh_token ?? current.refreshToken,
    expiresAtEpochSec: Math.floor(nowMs() / 1000) + (tokens.expires_in ?? 3600),
    user: { id: sub, email },
    access_token: tokens.access_token,
  };
  savePersistedSession(updated);
  return updated;
}

export async function restoreCognitoSession(
  configOverride?: CognitoPublicConfig,
  fetchFn: typeof fetch = fetch,
  nowMs: () => number = () => Date.now()
): Promise<AuthSession | null> {
  const stored = loadPersistedSession();
  if (!stored) return null;
  const nowSec = Math.floor(nowMs() / 1000);
  if (stored.expiresAtEpochSec - nowSec > 60) {
    return stored;
  }
  try {
    return await refreshCognitoSession(stored, configOverride, fetchFn, nowMs);
  } catch {
    savePersistedSession(null);
    return null;
  }
}

export async function logoutCognitoSession(
  session: AuthSession | null,
  configOverride?: CognitoPublicConfig,
  fetchFn: typeof fetch = fetch
): Promise<void> {
  const config = configOverride ?? getConfiguredAuthProvider().cognito;
  getSafeStorage("session")?.removeItem(PKCE_STORAGE_KEY);
  savePersistedSession(null);

  if (session?.refreshToken && config.clientId && config.hostedUiDomain) {
    const form = new URLSearchParams({
      token: session.refreshToken,
      client_id: config.clientId,
    });
    await fetchFn(`https://${config.hostedUiDomain}/oauth2/revoke`, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: form.toString(),
    }).catch(() => undefined);
  }
}
