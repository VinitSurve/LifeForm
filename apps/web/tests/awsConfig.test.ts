import { describe, expect, it, vi } from "vitest";
import {
  buildCognitoAuthorizeUrl,
  buildCognitoLogoutUrl,
  getConfiguredAuthProvider,
  resolveAnatomyAssetUrl,
  resolveAnatomyManifestBaseUrl,
} from "../src/lib/authProvider";
import {
  beginCognitoLoginUrl,
  handleCognitoCallbackUrl,
  logoutCognitoSession,
  refreshCognitoSession,
  restoreCognitoSession,
} from "../src/lib/cognitoAuth";
import {
  computeUtf8Sha256Base64,
  deleteEncryptedVaultBackup,
  listEncryptedVaultBackups,
  parseEncryptedEnvelopeHeader,
} from "../src/lib/cloudBackup";

function makeFakeJwt(payload: Record<string, unknown>): string {
  const b64 = (obj: unknown) =>
    btoa(JSON.stringify(obj)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  return `${b64({ alg: "RS256", typ: "JWT" })}.${b64(payload)}.sig`;
}

describe("AWS Cognito, S3 & CloudFront adapters (Web)", () => {
  const cognitoConfig = {
    region: "ap-south-1",
    userPoolId: "ap-south-1_DemoPool",
    clientId: "demo-client-id",
    hostedUiDomain: "lifeform-auth.auth.ap-south-1.amazoncognito.com",
    redirectUri: "http://localhost:5173/auth/callback",
    logoutUri: "http://localhost:5173/auth",
  };

  it("constructs Cognito PKCE authorize and logout URLs", () => {
    const desc = getConfiguredAuthProvider({
      VITE_COGNITO_REGION: "ap-south-1",
      VITE_COGNITO_USER_POOL_ID: "ap-south-1_DemoPool",
      VITE_COGNITO_CLIENT_ID: "demo-client-id",
      VITE_COGNITO_DOMAIN: "lifeform-auth.auth.ap-south-1.amazoncognito.com",
      VITE_COGNITO_REDIRECT_URI: "https://app.example.com/auth/callback",
    });
    expect(desc.provider).toBe("cognito");
    expect(desc.configured).toBe(true);
    const url = buildCognitoAuthorizeUrl(desc.cognito, "challenge-xyz", "state-123", {
      identityProvider: "Google",
    });
    expect(url).toContain("https://lifeform-auth.auth.ap-south-1.amazoncognito.com/oauth2/authorize?");
    expect(url).toContain("code_challenge_method=S256");
    expect(url).toContain("identity_provider=Google");
    expect(url).toContain("prompt=select_account");
    expect(url).not.toContain("login_hint=");
    expect(url).toContain("state=state-123");

    const hostedUrl = buildCognitoAuthorizeUrl(desc.cognito, "challenge-xyz", "state-456");
    expect(hostedUrl).not.toContain("prompt=");

    expect(buildCognitoLogoutUrl(cognitoConfig)).toContain("/logout?client_id=demo-client-id");
  });

  it("completes Cognito PKCE code exchange, refresh, restore, replay rejection & logout revoke", async () => {
    window.sessionStorage.clear();
    window.localStorage.clear();

    const authUrl = await beginCognitoLoginUrl({ identityProvider: "Google" }, cognitoConfig);
    expect(new URL(authUrl).searchParams.get("state")).toBeTruthy();

    await expect(
      handleCognitoCallbackUrl(
        `http://localhost:5173/auth/callback?code=c1&state=wrong-state`,
        cognitoConfig
      )
    ).rejects.toThrow(/state mismatch|No pending/i);

    const authUrl2 = await beginCognitoLoginUrl({ identityProvider: "Google" }, cognitoConfig);
    const state2 = new URL(authUrl2).searchParams.get("state")!;
    const idJwt = makeFakeJwt({ sub: "cog-uuid-1", email: "user@example.test" });

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const target = String(input);
      if (target.endsWith("/oauth2/token")) {
        return new Response(
          JSON.stringify({
            id_token: idJwt,
            access_token: "acc-token-1",
            refresh_token: "ref-token-1",
            expires_in: 3600,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (target.endsWith("/oauth2/revoke")) {
        return new Response("", { status: 200 });
      }
      return new Response("Not Found", { status: 404 });
    });

    const nowMs = 1_700_000_000_000;
    const session = await handleCognitoCallbackUrl(
      `http://localhost:5173/auth/callback?code=code-once&state=${encodeURIComponent(state2)}`,
      cognitoConfig,
      fetchMock as unknown as typeof fetch,
      () => nowMs
    );
    expect(session.user.id).toBe("cog-uuid-1");
    expect(session.user.email).toBe("user@example.test");
    expect(session.access_token).toBe("acc-token-1");
    expect(session.idToken).toBe(idJwt);

    // Replayed code rejected even with fresh PKCE state
    const authUrl3 = await beginCognitoLoginUrl({ identityProvider: "Google" }, cognitoConfig);
    const state3 = new URL(authUrl3).searchParams.get("state")!;
    await expect(
      handleCognitoCallbackUrl(
        `http://localhost:5173/auth/callback?code=code-once&state=${encodeURIComponent(state3)}`,
        cognitoConfig,
        fetchMock as unknown as typeof fetch
      )
    ).rejects.toThrow(/replayed/i);

    const restored = await restoreCognitoSession(cognitoConfig, fetchMock as unknown as typeof fetch, () => nowMs + 4000_000);
    expect(restored?.user.id).toBe("cog-uuid-1");

    const refreshed = await refreshCognitoSession(session, cognitoConfig, fetchMock as unknown as typeof fetch);
    expect(refreshed.accessToken).toBe("acc-token-1");

    await logoutCognitoSession(session, cognitoConfig, fetchMock as unknown as typeof fetch);
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/oauth2/revoke"),
      expect.objectContaining({ method: "POST" })
    );
  });

  it("resolves manifest and GLB URLs via HTTPS CloudFront CDN or local bundle consistently", () => {
    expect(resolveAnatomyManifestBaseUrl({})).toBe("/anatomy");
    expect(resolveAnatomyAssetUrl("/anatomy/cardiovascular.glb", {})).toBe("/anatomy/cardiovascular.glb");
    expect(resolveAnatomyManifestBaseUrl({ VITE_ANATOMY_CDN_URL: "https://d123.cloudfront.net/" })).toBe(
      "https://d123.cloudfront.net/anatomy"
    );
    expect(
      resolveAnatomyAssetUrl("/anatomy/cardiovascular.glb", { VITE_ANATOMY_CDN_URL: "https://d123.cloudfront.net/" })
    ).toBe("https://d123.cloudfront.net/anatomy/cardiovascular.glb");
    expect(resolveAnatomyAssetUrl("/anatomy/skeletal.glb", { VITE_ANATOMY_CDN_URL: "http://insecure.example.com" })).toBe(
      "/anatomy/skeletal.glb"
    );
  });

  it("computes SHA-256 base64 digest, rejects plaintext payloads, and lists/deletes S3 backups", async () => {
    expect(() =>
      parseEncryptedEnvelopeHeader(JSON.stringify({ diagnosis: "plaintext-forbidden" }))
    ).toThrow(/LIFEFORM_ENCRYPTED_BACKUP_V1/);

    const validJson = JSON.stringify({
      format: "LIFEFORM_ENCRYPTED_BACKUP_V1",
      cipher: "AES-256-GCM",
      kdf: "PBKDF2-SHA256-210000",
      salt: [1, 2, 3],
      iv: [4, 5, 6],
      ciphertext: [7, 8, 9],
    });
    const digest = await computeUtf8Sha256Base64(validJson);
    expect(digest.sha256Base64).toMatch(/^[A-Za-z0-9+/]{43}=$/);

    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ items: [{ backup_id: "snap_01", object_key: "backups/u/snap_01.lifeform-enc.json", size_bytes: 512, last_modified: "", etag: "a" }] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ deleted: true, backup_id: "snap_01" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );

    const items = await listEncryptedVaultBackups("id-jwt", "http://localhost:8000/api/v1");
    expect(items).toHaveLength(1);
    await deleteEncryptedVaultBackup("snap_01", "id-jwt", "http://localhost:8000/api/v1");
    fetchSpy.mockRestore();
  });
});
