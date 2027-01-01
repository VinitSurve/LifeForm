/**
 * Auth provider abstraction preserving Supabase Auth as active default
 * while preparing AWS Cognito User Pool (OAuth 2.0 PKCE) configuration.
 */

export type AuthProviderKind = "supabase" | "cognito";

export interface CognitoPublicConfig {
  region: string;
  userPoolId: string;
  clientId: string;
  hostedUiDomain: string;
  redirectUri: string;
}

export interface AuthProviderDescriptor {
  provider: AuthProviderKind;
  configured: boolean;
  label: string;
  cognito?: CognitoPublicConfig;
}

export function getConfiguredAuthProvider(env: Record<string, string | undefined> = import.meta.env): AuthProviderDescriptor {
  const rawProvider = (env.VITE_AUTH_PROVIDER || "supabase").toLowerCase().trim();
  if (rawProvider === "cognito") {
    const region = (env.VITE_COGNITO_REGION || "ap-south-1").trim();
    const userPoolId = (env.VITE_COGNITO_USER_POOL_ID || "").trim();
    const clientId = (env.VITE_COGNITO_CLIENT_ID || "").trim();
    const hostedUiDomain = (env.VITE_COGNITO_DOMAIN || "").trim().replace(/^https?:\/\//, "").replace(/\/+$/, "");
    const redirectUri =
      (env.VITE_COGNITO_REDIRECT_URI || "").trim() ||
      (typeof window !== "undefined" ? `${window.location.origin}/auth/callback` : "http://localhost:5173/auth/callback");
    const configured = Boolean(userPoolId && clientId && hostedUiDomain);

    return {
      provider: "cognito",
      configured,
      label: "AWS Cognito (Google Federated OAuth 2.0 PKCE)",
      cognito: { region, userPoolId, clientId, hostedUiDomain, redirectUri },
    };
  }

  const supabaseConfigured = Boolean(env.VITE_SUPABASE_URL && env.VITE_SUPABASE_PUBLISHABLE_KEY);
  return {
    provider: "supabase",
    configured: supabaseConfigured,
    label: "Supabase Auth (Google OAuth 2.0)",
  };
}

export function buildCognitoAuthorizeUrl(
  config: CognitoPublicConfig,
  codeChallenge: string,
  state: string
): string {
  const params = new URLSearchParams({
    client_id: config.clientId,
    response_type: "code",
    scope: "openid email profile",
    redirect_uri: config.redirectUri,
    code_challenge_method: "S256",
    code_challenge: codeChallenge,
    state,
    identity_provider: "Google",
  });
  return `https://${config.hostedUiDomain}/oauth2/authorize?${params.toString()}`;
}

export function resolveAnatomyManifestBaseUrl(env: Record<string, string | undefined> = import.meta.env): string {
  const cdnUrl = (env.VITE_ANATOMY_CDN_URL || "").trim().replace(/\/+$/, "");
  if (cdnUrl && cdnUrl.startsWith("https://")) {
    return cdnUrl.endsWith("/anatomy") ? cdnUrl : `${cdnUrl}/anatomy`;
  }
  return "/anatomy";
}

export function resolveAnatomyAssetUrl(
  assetPath: string,
  env: Record<string, string | undefined> = import.meta.env
): string {
  const normalizedPath = assetPath.trim().startsWith("/") ? assetPath.trim() : `/${assetPath.trim()}`;
  const cdnUrl = (env.VITE_ANATOMY_CDN_URL || "").trim().replace(/\/+$/, "");
  if (!cdnUrl || !cdnUrl.startsWith("https://")) {
    return normalizedPath;
  }
  const cdnOrigin = cdnUrl.endsWith("/anatomy") ? cdnUrl.slice(0, -"/anatomy".length) : cdnUrl;
  const withPrefix = normalizedPath.startsWith("/anatomy/") ? normalizedPath : `/anatomy${normalizedPath}`;
  return `${cdnOrigin}${withPrefix}`;
}
