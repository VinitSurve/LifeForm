import { describe, expect, it } from "vitest";
import {
  buildCognitoAuthorizeUrl,
  getConfiguredAuthProvider,
  resolveAnatomyAssetUrl,
  resolveAnatomyManifestBaseUrl,
} from "../src/lib/authProvider";
import { computeUtf8Sha256Base64, parseEncryptedEnvelopeHeader } from "../src/lib/cloudBackup";

describe("AWS migration adapters (Web)", () => {
  it("defaults safely to Supabase Auth without Cognito config", () => {
    const desc = getConfiguredAuthProvider({
      VITE_SUPABASE_URL: "https://fqbsbqvtfnvjlaaexibr.supabase.co",
      VITE_SUPABASE_PUBLISHABLE_KEY: "sb_publishable_dummy",
    });
    expect(desc.provider).toBe("supabase");
    expect(desc.configured).toBe(true);
  });

  it("constructs Cognito PKCE Google authorize URL when enabled", () => {
    const desc = getConfiguredAuthProvider({
      VITE_AUTH_PROVIDER: "cognito",
      VITE_COGNITO_REGION: "ap-south-1",
      VITE_COGNITO_USER_POOL_ID: "ap-south-1_DemoPool",
      VITE_COGNITO_CLIENT_ID: "demo-client-id",
      VITE_COGNITO_DOMAIN: "lifeform-auth.auth.ap-south-1.amazoncognito.com",
      VITE_COGNITO_REDIRECT_URI: "https://app.example.com/auth/callback",
    });
    expect(desc.provider).toBe("cognito");
    expect(desc.configured).toBe(true);
    const url = buildCognitoAuthorizeUrl(desc.cognito!, "challenge-xyz", "state-123");
    expect(url).toContain("https://lifeform-auth.auth.ap-south-1.amazoncognito.com/oauth2/authorize?");
    expect(url).toContain("code_challenge_method=S256");
    expect(url).toContain("identity_provider=Google");
    expect(url).toContain("state=state-123");
  });

  it("resolves manifest and GLB URLs via HTTPS CloudFront CDN or local bundle consistently", () => {
    expect(resolveAnatomyManifestBaseUrl({})).toBe("/anatomy");
    expect(resolveAnatomyAssetUrl("/anatomy/cardiovascular.glb", {})).toBe("/anatomy/cardiovascular.glb");

    expect(resolveAnatomyManifestBaseUrl({ VITE_ANATOMY_CDN_URL: "https://d123.cloudfront.net/" })).toBe(
      "https://d123.cloudfront.net/anatomy"
    );
    expect(resolveAnatomyManifestBaseUrl({ VITE_ANATOMY_CDN_URL: "https://d123.cloudfront.net/anatomy/" })).toBe(
      "https://d123.cloudfront.net/anatomy"
    );
    expect(
      resolveAnatomyAssetUrl("/anatomy/cardiovascular.glb", { VITE_ANATOMY_CDN_URL: "https://d123.cloudfront.net/" })
    ).toBe("https://d123.cloudfront.net/anatomy/cardiovascular.glb");
    expect(
      resolveAnatomyAssetUrl("skeletal.glb", { VITE_ANATOMY_CDN_URL: "https://d123.cloudfront.net/anatomy" })
    ).toBe("https://d123.cloudfront.net/anatomy/skeletal.glb");

    // Non-HTTPS CDN values fall back safely to bundled assets
    expect(resolveAnatomyAssetUrl("/anatomy/skeletal.glb", { VITE_ANATOMY_CDN_URL: "http://insecure.example.com" })).toBe(
      "/anatomy/skeletal.glb"
    );
  });

  it("computes SHA-256 base64 digest and rejects plaintext payloads before S3 upload", async () => {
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
    const valid = parseEncryptedEnvelopeHeader(validJson);
    expect(valid.format).toBe("LIFEFORM_ENCRYPTED_BACKUP_V1");

    const digest = await computeUtf8Sha256Base64(validJson);
    expect(digest.byteLength).toBe(new TextEncoder().encode(validJson).byteLength);
    expect(digest.sha256Base64).toMatch(/^[A-Za-z0-9+/]{43}=$/);
  });
});
