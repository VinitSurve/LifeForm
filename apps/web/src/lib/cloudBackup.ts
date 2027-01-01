/**
 * Client-side encrypted S3 cloud backup adapter.
 * Plaintext health payloads NEVER leave the browser; passphrase derivation (PBKDF2-SHA256)
 * and AES-256-GCM encryption occur locally before requesting a size- and checksum-bound S3 presign.
 */

import { createEncryptedBackupBundle, restoreEncryptedBackupBundle } from "./cryptoVault";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) || "http://localhost:8000/api/v1";

export interface EncryptedBackupEnvelopeSummary {
  format: string;
  cipher: string;
  kdf: string;
}

export function parseEncryptedEnvelopeHeader(bundleJson: string): EncryptedBackupEnvelopeSummary {
  const parsed = JSON.parse(bundleJson) as {
    format?: unknown;
    cipher?: unknown;
    kdf?: unknown;
    ciphertext?: unknown;
    salt?: unknown;
    iv?: unknown;
  };
  if (
    parsed.format !== "LIFEFORM_ENCRYPTED_BACKUP_V1" ||
    parsed.cipher !== "AES-256-GCM" ||
    typeof parsed.kdf !== "string" ||
    !parsed.kdf.startsWith("PBKDF2-SHA256") ||
    !Array.isArray(parsed.ciphertext) ||
    !Array.isArray(parsed.salt) ||
    !Array.isArray(parsed.iv)
  ) {
    throw new Error("Refusing cloud upload: payload is not a valid LIFEFORM_ENCRYPTED_BACKUP_V1 ciphertext bundle.");
  }
  return {
    format: parsed.format,
    cipher: parsed.cipher,
    kdf: parsed.kdf,
  };
}

export async function computeUtf8Sha256Base64(text: string): Promise<{
  byteLength: number;
  sha256Base64: string;
}> {
  const bytes = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  const digestBytes = new Uint8Array(digest);
  let binary = "";
  for (let i = 0; i < digestBytes.byteLength; i++) {
    binary += String.fromCharCode(digestBytes[i]);
  }
  return {
    byteLength: bytes.byteLength,
    sha256Base64: btoa(binary),
  };
}

export async function uploadEncryptedVaultBackup(
  vaultSnapshot: unknown,
  passphrase: string,
  backupId: string,
  accessToken: string,
  apiBase: string = API_BASE
): Promise<{ objectKey: string; bucket: string }> {
  const encryptedJson = await createEncryptedBackupBundle(vaultSnapshot, passphrase);
  const header = parseEncryptedEnvelopeHeader(encryptedJson);
  const { byteLength, sha256Base64 } = await computeUtf8Sha256Base64(encryptedJson);

  const presignResp = await fetch(`${apiBase}/cloud/backup/presign-upload`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify({
      backup_id: backupId,
      envelope_format: header.format,
      cipher_algorithm: header.cipher,
      kdf_algorithm: header.kdf,
      content_length_bytes: byteLength,
      content_sha256_b64: sha256Base64,
    }),
  });
  if (!presignResp.ok) {
    const err = await presignResp.json().catch(() => ({ message: "Failed to authorize encrypted backup upload." }));
    throw new Error(err.message || "Failed to authorize encrypted backup upload.");
  }

  const presigned = (await presignResp.json()) as {
    bucket: string;
    object_key: string;
    upload_url: string;
    direct_upload?: boolean;
    required_headers: Record<string, string>;
  };

  const putHeaders: Record<string, string> = {
    ...presigned.required_headers,
    ...(presigned.direct_upload ? { Authorization: `Bearer ${accessToken}` } : {}),
  };

  const putResp = await fetch(presigned.upload_url, {
    method: "PUT",
    headers: putHeaders,
    body: encryptedJson,
  });
  if (!putResp.ok) {
    throw new Error(`Encrypted backup upload failed with HTTP ${putResp.status}.`);
  }

  return {
    objectKey: presigned.object_key,
    bucket: presigned.bucket,
  };
}

export async function downloadAndDecryptVaultBackup<T>(
  backupId: string,
  passphrase: string,
  accessToken: string,
  apiBase: string = API_BASE
): Promise<T> {
  const presignResp = await fetch(`${apiBase}/cloud/backup/presign-download`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${accessToken}`,
    },
    body: JSON.stringify({ backup_id: backupId }),
  });
  if (!presignResp.ok) {
    const err = await presignResp.json().catch(() => ({ message: "Failed to authorize backup download." }));
    throw new Error(err.message || "Failed to authorize backup download.");
  }

  const presigned = (await presignResp.json()) as {
    download_url: string;
    direct_download?: boolean;
  };
  const dlResp = await fetch(presigned.download_url, {
    method: "GET",
    headers: presigned.direct_download ? { Authorization: `Bearer ${accessToken}` } : undefined,
  });
  if (!dlResp.ok) {
    throw new Error(`Encrypted backup download failed with HTTP ${dlResp.status}.`);
  }

  const encryptedJson = await dlResp.text();
  return restoreEncryptedBackupBundle<T>(encryptedJson, passphrase);
}

export interface RemoteBackupItem {
  backup_id: string;
  object_key: string;
  size_bytes: number;
  last_modified: string;
  etag: string;
}

export async function listEncryptedVaultBackups(
  accessToken: string,
  apiBase: string = API_BASE
): Promise<RemoteBackupItem[]> {
  const resp = await fetch(`${apiBase}/cloud/backups`, {
    method: "GET",
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ message: "Failed to list cloud backups." }));
    throw new Error(err.message || "Failed to list cloud backups.");
  }
  const data = (await resp.json()) as { items?: RemoteBackupItem[] };
  return data.items ?? [];
}

export async function deleteEncryptedVaultBackup(
  backupId: string,
  accessToken: string,
  apiBase: string = API_BASE
): Promise<void> {
  const resp = await fetch(`${apiBase}/cloud/backups/${encodeURIComponent(backupId)}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ message: "Failed to delete cloud backup." }));
    throw new Error(err.message || "Failed to delete cloud backup.");
  }
}
