/**
 * LIFEFORM Local-First Encrypted Vault (Web Crypto AES-GCM 256-bit + IndexedDB).
 * Health records, profile metrics, and timelines stay encrypted at rest on this device.
 */

const DB_NAME = "lifeform_encrypted_vault";
const DB_VERSION = 1;
const KEY_STORE = "keys";
const DATA_STORE = "records";
const DEVICE_KEY_ID = "lifeform-device-aes-gcm-v1";

function openVaultDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains(KEY_STORE)) db.createObjectStore(KEY_STORE);
      if (!db.objectStoreNames.contains(DATA_STORE)) db.createObjectStore(DATA_STORE);
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function idbGet<T>(db: IDBDatabase, store: string, key: string): Promise<T | undefined> {
  return new Promise((resolve, reject) => {
    const tx = db.transaction(store, "readonly");
    const req = tx.objectStore(store).get(key);
    req.onsuccess = () => resolve(req.result as T | undefined);
    req.onerror = () => reject(req.error);
  });
}

function idbPut(db: IDBDatabase, store: string, key: string, value: unknown): Promise<void> {
  return new Promise((resolve, reject) => {
    const tx = db.transaction(store, "readwrite");
    const req = tx.objectStore(store).put(value, key);
    req.onsuccess = () => resolve();
    req.onerror = () => reject(req.error);
  });
}

async function getOrCreateDeviceKey(db: IDBDatabase): Promise<CryptoKey> {
  const existing = await idbGet<CryptoKey>(db, KEY_STORE, DEVICE_KEY_ID);
  if (existing) return existing;

  // Non-extractable AES-256-GCM key persisted safely in IndexedDB structured clone
  const generated = await crypto.subtle.generateKey(
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"]
  );
  await idbPut(db, KEY_STORE, DEVICE_KEY_ID, generated);
  return generated;
}

interface EncryptedEnvelope {
  v: 1;
  alg: "AES-GCM";
  iv: number[];
  ciphertext: number[];
  updatedAt: string;
}

export async function saveEncryptedVaultItem<T>(key: string, data: T): Promise<void> {
  if (typeof indexedDB === "undefined" || !crypto?.subtle) {
    return;
  }
  const db = await openVaultDb();
  const aesKey = await getOrCreateDeviceKey(db);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const encoded = new TextEncoder().encode(JSON.stringify(data));
  const cipher = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, aesKey, encoded);

  const envelope: EncryptedEnvelope = {
    v: 1,
    alg: "AES-GCM",
    iv: Array.from(iv),
    ciphertext: Array.from(new Uint8Array(cipher)),
    updatedAt: new Date().toISOString(),
  };
  await idbPut(db, DATA_STORE, key, envelope);
}

export async function loadEncryptedVaultItem<T>(key: string): Promise<T | null> {
  if (typeof indexedDB === "undefined" || !crypto?.subtle) {
    return null;
  }
  const db = await openVaultDb();
  const envelope = await idbGet<EncryptedEnvelope>(db, DATA_STORE, key);
  if (!envelope) return null;

  const aesKey = await getOrCreateDeviceKey(db);
  const iv = new Uint8Array(envelope.iv);
  const ciphertext = new Uint8Array(envelope.ciphertext);
  const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv }, aesKey, ciphertext);
  return JSON.parse(new TextDecoder().decode(plain)) as T;
}

export async function wipeEncryptedVault(): Promise<void> {
  if (typeof indexedDB === "undefined") return;
  await new Promise<void>((resolve, reject) => {
    const req = indexedDB.deleteDatabase(DB_NAME);
    req.onsuccess = () => resolve();
    req.onerror = () => reject(req.error);
  });
}

export async function createEncryptedBackupBundle(payload: unknown, passphrase: string): Promise<string> {
  if (passphrase.length < 8) {
    throw new Error("Backup passphrase must be at least 8 characters.");
  }
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const keyMaterial = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(passphrase),
    "PBKDF2",
    false,
    ["deriveKey"]
  );
  const derivedKey = await crypto.subtle.deriveKey(
    { name: "PBKDF2", salt, iterations: 210_000, hash: "SHA-256" },
    keyMaterial,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt"]
  );
  const encrypted = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv },
    derivedKey,
    new TextEncoder().encode(JSON.stringify(payload))
  );
  return JSON.stringify(
    {
      format: "LIFEFORM_ENCRYPTED_BACKUP_V1",
      kdf: "PBKDF2-SHA256-210000",
      cipher: "AES-256-GCM",
      salt: Array.from(salt),
      iv: Array.from(iv),
      ciphertext: Array.from(new Uint8Array(encrypted)),
      exportedAt: new Date().toISOString(),
    },
    null,
    2
  );
}

export async function restoreEncryptedBackupBundle<T>(bundleJson: string, passphrase: string): Promise<T> {
  if (passphrase.length < 8) {
    throw new Error("Passphrase must be at least 8 characters.");
  }
  const parsed = JSON.parse(bundleJson) as {
    format?: string;
    salt?: number[];
    iv?: number[];
    ciphertext?: number[];
  };
  if (
    parsed.format !== "LIFEFORM_ENCRYPTED_BACKUP_V1" ||
    !Array.isArray(parsed.salt) ||
    !Array.isArray(parsed.iv) ||
    !Array.isArray(parsed.ciphertext)
  ) {
    throw new Error("Invalid LIFEFORM encrypted backup format.");
  }
  const salt = new Uint8Array(parsed.salt);
  const iv = new Uint8Array(parsed.iv);
  const ciphertext = new Uint8Array(parsed.ciphertext);

  const keyMaterial = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(passphrase),
    "PBKDF2",
    false,
    ["deriveKey"]
  );
  const derivedKey = await crypto.subtle.deriveKey(
    { name: "PBKDF2", salt, iterations: 210_000, hash: "SHA-256" },
    keyMaterial,
    { name: "AES-GCM", length: 256 },
    false,
    ["decrypt"]
  );
  const decrypted = await crypto.subtle.decrypt({ name: "AES-GCM", iv }, derivedKey, ciphertext);
  return JSON.parse(new TextDecoder().decode(decrypted)) as T;
}
