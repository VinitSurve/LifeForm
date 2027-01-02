/**
 * Auth & AWS asset endpoint configuration (Amazon Cognito OAuth 2.0 PKCE + CloudFront CDN).
 */

export interface CognitoPublicConfig {
  region: string;
  userPoolId: string;
  clientId: string;
  hostedUiDomain: string;
  redirectUri: string;
  logoutUri: string;
}

export interface AuthProviderDescriptor {
  provider: "cognito";
  configured: boolean;
  label: string;
  cognito: CognitoPublicConfig;
}

export function getConfiguredAuthProvider(
  env: Record<string, string | undefined> = import.meta.env
): AuthProviderDescriptor {
  const region = (env.VITE_COGNITO_REGION || "ap-south-1").trim();
  const userPoolId = (env.VITE_COGNITO_USER_POOL_ID || "").trim();
  const clientId = (env.VITE_COGNITO_CLIENT_ID || "").trim();
  const hostedUiDomain = (env.VITE_COGNITO_DOMAIN || "")
    .trim()
    .replace(/^https?:\/\//, "")
    .replace(/\/+$/, "");
  const defaultOrigin = typeof window !== "undefined" ? window.location.origin : "http://localhost:5173";
  const redirectUri = (env.VITE_COGNITO_REDIRECT_URI || "").trim() || `${defaultOrigin}/auth/callback`;
  const logoutUri = (env.VITE_COGNITO_LOGOUT_URI || "").trim() || `${defaultOrigin}/auth`;
  const configured = Boolean(userPoolId && clientId && hostedUiDomain);

  return {
    provider: "cognito",
    configured,
    label: "AWS Cognito (Google Federated OAuth 2.0 PKCE)",
    cognito: { region, userPoolId, clientId, hostedUiDomain, redirectUri, logoutUri },
  };
}

export function buildCognitoAuthorizeUrl(
  config: CognitoPublicConfig,
  codeChallenge: string,
  state: string,
  options?: {
    identityProvider?: "Google" | null;
    screenHint?: "signup" | "login";
    prompt?: "select_account" | "login" | "none";
  }
): string {
  const params = new URLSearchParams({
    client_id: config.clientId,
    response_type: "code",
    scope: "openid email profile",
    redirect_uri: config.redirectUri,
    code_challenge_method: "S256",
    code_challenge: codeChallenge,
    state,
  });
  if (options?.identityProvider === "Google") {
    params.set("identity_provider", "Google");
    // Forwarded by Cognito Managed Login to Google so users can always choose an account.
    params.set("prompt", options.prompt ?? "select_account");
  } else if (options?.prompt) {
    params.set("prompt", options.prompt);
  }
  const path = options?.screenHint === "signup" ? "/signup" : "/oauth2/authorize";
  return `https://${config.hostedUiDomain}${path}?${params.toString()}`;
}

export function buildCognitoLogoutUrl(config: CognitoPublicConfig): string {
  const params = new URLSearchParams({
    client_id: config.clientId,
    logout_uri: config.logoutUri,
  });
  return `https://${config.hostedUiDomain}/logout?${params.toString()}`;
}

function shouldUseSameOriginAnatomy(cdnUrl: string): boolean {
  if (typeof window === "undefined") return false;
  try {
    const target = new URL(cdnUrl);
    if (target.origin === window.location.origin) return true;
    const isLocal =
      window.location.hostname === "localhost" ||
      window.location.hostname === "127.0.0.1";
    const isAmplifyPreview = window.location.hostname.endsWith(".amplify.app");
    // Amplify Hosting does not send cross-origin CORS headers on /anatomy/*.glb,
    // and every deployment bundles public/anatomy/* locally for same-origin & offline use.
    if ((isLocal || isAmplifyPreview) && target.hostname.endsWith(".amplify.app")) {
      return true;
    }
    return false;
  } catch {
    return true;
  }
}

export function resolveAnatomyManifestBaseUrl(
  env: Record<string, string | undefined> = import.meta.env
): string {
  const cdnUrl = (env.VITE_ANATOMY_CDN_URL || "").trim().replace(/\/+$/, "");
  if (cdnUrl && cdnUrl.startsWith("https://") && !shouldUseSameOriginAnatomy(cdnUrl)) {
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
  if (!cdnUrl || !cdnUrl.startsWith("https://") || shouldUseSameOriginAnatomy(cdnUrl)) {
    return normalizedPath;
  }
  const cdnOrigin = cdnUrl.endsWith("/anatomy") ? cdnUrl.slice(0, -"/anatomy".length) : cdnUrl;
  const withPrefix = normalizedPath.startsWith("/anatomy/") ? normalizedPath : `/anatomy${normalizedPath}`;
  return `${cdnOrigin}${withPrefix}`;
}
