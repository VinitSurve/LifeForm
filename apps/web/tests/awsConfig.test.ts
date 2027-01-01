import { describe, expect, it } from "vitest";
import {
  buildCognitoAuthorizeUrl,
  getConfiguredAuthProvider,
  resolveAnatomyManifestBaseUrl,
} from "../src/lib/authProvider";
import { parseEncryptedEnvelopeHeader } from "../src/lib/cloudBackup";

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

  it("uses HTTPS CloudFront CDN only when valid HTTPS URL is configured", () => {
    expect(resolveAnatomyManifestBaseUrl({})).toBe("/anatomy");
    expect(resolveAnatomyManifestBaseUrl({ VITE_ANATOMY_CDN_URL: "https://d123.cloudfront.net/" })).toBe(
      "https://d123.cloudfront.net"
    );
  });

  it("rejects plaintext payloads before presigned S3 upload", () => {
    expect(() =>
      parseEncryptedEnvelopeHeader(JSON.stringify({ diagnosis: "plaintext-forbidden" }))
    ).toThrow(/LIFEFORM_ENCRYPTED_BACKUP_V1/);

    const valid = parseEncryptedEnvelopeHeader(
      JSON.stringify({
        format: "LIFEFORM_ENCRYPTED_BACKUP_V1",
        cipher: "AES-256-GCM",
        kdf: "PBKDF2-SHA256-210000",
        salt: [1, 2, 3],
        iv: [4, 5, 6],
        ciphertext: [7, 8, 9],
      })
    );
    expect(valid.format).toBe("LIFEFORM_ENCRYPTED_BACKUP_V1");
  });
});
