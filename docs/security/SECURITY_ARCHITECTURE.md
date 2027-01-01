# LIFEFORM Security & Local-First Encryption Architecture

## 1. Threat Model & Core Boundaries
- **Identity vs. Health Data Separation:** Supabase Auth (`fqbsbqvtfnvjlaaexibr.supabase.co`) handles Google OAuth identity and minimal non-sensitive preferences (`supabase/migrations/20270101000000_minimal_account_metadata.sql` with strict Row-Level Security). Medical PDFs, lab results, measurements, and timelines are **never** uploaded to Supabase Storage or public tables.
- **Credential Hygiene:**
  - `.env.local` and `client_secret_*.json` are excluded via `.gitignore`.
  - Frontend bundles ONLY `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY`—never service-role keys.
  - Backend verifies Supabase Bearer JWTs via JWKS (`RS256`/`ES256`, `aud="authenticated"`, `iss="<SUPABASE_URL>/auth/v1"`).

## 2. Encryption at Rest Across Platforms
| Platform | Encryption Primitive | Key Storage | Storage Location |
| :--- | :--- | :--- | :--- |
| **Web (`apps/web`)** | Web Crypto API `AES-GCM` (256-bit, random 96-bit IV per write) | Non-extractable `CryptoKey` in IndexedDB `keys` store | IndexedDB `records` store + PBKDF2-SHA256 (210k iters) encrypted JSON export |
| **Android (`apps/android`)** | `Cipher("AES/GCM/NoPadding")` (256-bit key, 128-bit auth tag) | `AndroidKeyStore` hardware-backed `KeyGenParameterSpec` | App-private `context.filesDir/lifeform_vault.enc` (`android:allowBackup="false"`) |
| **iOS (`apps/ios`)** | Apple `CryptoKit` `AES.GCM.seal` (256-bit) | iOS/macOS Keychain (`kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`) | Application Support `lifeform_vault.sealed` with `.completeFileProtection` |

## 3. PWA Cache & Telemetry Safety
- `apps/web/public/sw.js` caches **only** the public static shell (`/`, `/index.html`, `/manifest.webmanifest`, `/icons/*`, `/assets/*`) and explicitly bypasses `/api/*` and `supabase.co`.
- Zero health data is emitted in console logs, crash reports, or analytics telemetry.
