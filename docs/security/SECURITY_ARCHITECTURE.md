# LIFEFORM Security & Local-First Encryption Architecture

## 1. Threat Model & Core Boundaries
- **Identity vs. Health Data Separation:** Amazon Cognito User Pool (Google Federated OAuth 2.0 Authorization Code + PKCE `S256`) handles authentication across Web, Android, and iOS. Medical PDFs, raw lab texts, and passphrases remain strictly on user devices (`IndexedDB` / `AndroidKeyStore` / `Keychain`) and are **never** stored plaintext in Amazon RDS PostgreSQL or public S3 buckets.
- **Credential Hygiene:**
  - `.env.local` and `client_secret_*.json` are excluded via `.gitignore`.
  - Web and mobile clients contain ONLY public Cognito identifiers (`COGNITO_DOMAIN`, `COGNITO_CLIENT_ID`, `COGNITO_USER_POOL_ID`, `COGNITO_REGION`) — zero OAuth client secrets or IAM credentials.
  - FastAPI backend verifies Cognito Bearer JWTs via JWKS (`RS256`, `iss=https://cognito-idp.<region>.amazonaws.com/<pool_id>`, `token_use` in `("id", "access")`, matching `aud`/`client_id`, `exp`, and `sub`).
- **Private Encrypted Cloud Backup Boundary:**
  - S3 backup objects live solely under user-scoped keys `backups/{cognito_sub}/{backup_id}.lifeform-enc.json`.
  - Backend requires `LIFEFORM_ENCRYPTED_BACKUP_V1`, `AES-256-GCM`, `PBKDF2-SHA256`, explicit byte size bounds (`<= 25 MiB`), mandatory 32-byte `ChecksumSHA256`, and SSE-S3/KMS encryption headers before issuing presigned URLs.

## 2. Encryption at Rest Across Platforms
| Platform | Encryption Primitive | Key Storage | Storage Location |
| :--- | :--- | :--- | :--- |
| **Web (`apps/web`)** | Web Crypto API `AES-GCM` (256-bit, random 96-bit IV per write) | Non-extractable `CryptoKey` in IndexedDB `keys` store | IndexedDB `records` store + PBKDF2-SHA256 (210k iters) `LIFEFORM_ENCRYPTED_BACKUP_V1` export / private S3 backup |
| **Android (`apps/android`)** | `Cipher("AES/GCM/NoPadding")` (256-bit key, 128-bit auth tag) | `AndroidKeyStore` hardware-backed `KeyGenParameterSpec` | App-private `context.filesDir/lifeform_vault.enc` (`android:allowBackup="false"`) |
| **iOS (`apps/ios`)** | Apple `CryptoKit` `AES.GCM.seal` (256-bit) | iOS/macOS Keychain (`kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`) | Application Support `lifeform_vault.sealed` with `.completeFileProtection` |

## 3. PWA Cache & Telemetry Safety
- `apps/web/public/sw.js` caches **only** the public static shell (`/`, `/index.html`, `/manifest.webmanifest`, `/icons/*`, `/assets/*`) and explicitly bypasses `/api/*`, `amazoncognito.com`, and `amazonaws.com`.
- Zero health data is emitted in console logs, AWS Lambda audit logs, or crash telemetry.
