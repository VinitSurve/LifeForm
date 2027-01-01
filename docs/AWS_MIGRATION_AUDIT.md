# LIFEFORM — AWS Migration Architecture Audit

**Repository:** `https://github.com/VinitSurve/LifeForm` (public, branch `main`)  
**Target AWS Region:** `ap-south-1` (Mumbai, India — matching existing Supabase region)  
**Scope:** Code-first AWS migration readiness audit. **No AWS resources have been provisioned or activated.**

---

## 1. Current Architecture Inventory (Observed Codebase)

### 1.1 Authentication & Identity
- **Supabase Project:** Reference `fqbsbqvtfnvjlaaexibr` (`https://fqbsbqvtfnvjlaaexibr.supabase.co`), Google OAuth external provider enabled (`supabase/config.toml`).
- **Web (`apps/web/src/lib/supabase.ts`, `apps/web/src/pages/AuthPage.tsx`):**
  - Uses `@supabase/supabase-js` (`VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`).
  - Google sign-in via `sb.auth.signInWithOAuth({ provider: "google", options: { redirectTo: window.location.origin + "/" } })`.
  - Offline-first local guest mode (`setLocalGuestMode(true)`) allows full local vault usage without cloud auth.
- **Android (`apps/android/app/src/main/java/com/lifeform/app/auth/SupabaseOAuthManager.kt`):**
  - Native OAuth 2.0 Authorization Code flow with PKCE (`S256`), CSRF `state`, 10-minute PKCE TTL, replay protection, token exchange against `/auth/v1/token?grant_type=pkce`, and `/auth/v1/user` verification.
  - Deep link callback: `lifeform://auth/callback`.
- **iOS (`apps/ios/LifeForm/Core/SupabaseOAuthClient.swift`):**
  - Native OAuth 2.0 PKCE (`S256`) via `CryptoKit`, `AuthSessionTransport`, `OAuthSessionCipherStore`, and `lifeform://auth/callback` verification.
- **Backend FastAPI (`backend/app/core/auth.py`, `backend/app/core/config.py`):**
  - Verifies Supabase JWTs via PyJWT `PyJWKClient` against `SUPABASE_JWKS_URL` (`RS256` / `ES256`, `audience="authenticated"`), extracting `AuthenticatedUser(user_id, email, role)`.
  - `require_auth: bool = True` protects OCR, AI, and simulator routes; `/api/v1/health`, `/api/v1/meta/contracts`, and `/api/v1/anatomy/*` are public.

### 1.2 Database Schema & Migrations
- **Current SQL Migration (`supabase/migrations/20270101000000_minimal_account_metadata.sql`):**
  - Single table: `public.account_preferences` (`user_id` FK `auth.users(id)`, `preferred_language`, `measurement_unit_system`, `consent_local_analytics`, `consent_ai_explanations`, `consent_updated_at`, `deletion_requested_at`, `created_at`, `updated_at`) protected by 4 Supabase Row-Level Security (RLS) policies (`auth.uid() = user_id`).
  - Zero medical records, PDFs, or lab measurements are stored in Supabase PostgreSQL.

### 1.3 FastAPI Endpoints & Services (`backend/app/`)
- **Entrypoint (`backend/app/main.py`):** FastAPI with CORS middleware (`LIFEFORM_CORS_ORIGINS`), `X-Request-Id` middleware, structured `LifeFormError` handlers, mounted under `/api/v1` (`backend/app/api/v1/router.py`).
- **Routes:**
  - `health.py`: `GET /api/v1/health`, `GET /api/v1/meta/contracts` (`packages/contracts/lifeform-domain.json`).
  - `ocr.py`: `POST /api/v1/records/extract-ocr` (authenticated; max 15 MB; `.pdf`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.tiff`, `.tif`; processed in-memory by `services/ocr.py` using `pypdf` + `pytesseract` with page number and confidence tracking; `requires_user_review=true`, `verification_status="unverified_ocr"`).
  - `analytics.py`: `POST /api/v1/analytics/*` deterministic longitudinal baseline & trend calculations using Python/NumPy/Pandas/SciPy.
  - `simulator.py`: `POST /api/v1/simulator/what-if` deterministic What If? calculator separating `evidence_based` and `exploratory` modes.
  - `ai.py`: `POST /api/v1/ai/explain` (`services/ai_adapter.py`) separates deterministic math from natural-language explanation; defaults to `local_grounded`, optionally calls local Ollama (`medgemma:2b` at `http://localhost:11434/api/generate`), and gracefully falls back if Ollama is offline.
  - `anatomy.py`: `GET /api/v1/anatomy/catalog`, `GET /api/v1/anatomy/systems/{system_id}` serving `assets/anatomy/manifest.json` metadata.

### 1.4 Medical Record Upload, Encryption & Storage
- **Web (`apps/web/src/lib/cryptoVault.ts`, `apps/web/src/store/useLifeFormStore.ts`):**
  - Primary vault stored in IndexedDB (`lifeform_encrypted_vault`) using a non-extractable Web Crypto `AES-GCM` 256-bit key.
  - Portable encrypted backup export/restore (`createEncryptedBackupBundle` / `restoreEncryptedBackupBundle`) uses `LIFEFORM_ENCRYPTED_BACKUP_V1` (`PBKDF2-SHA256-210000` + `AES-256-GCM` with random 16-byte salt and 12-byte IV).
  - API calls send uploaded files over memory directly to FastAPI `/api/v1/records/extract-ocr` for transient extraction only; files are not persisted server-side.
- **Android (`apps/android/.../security/KeystoreCryptoVault.kt`):**
  - Hardware-backed `AndroidKeyStore` AES-256-GCM (`lifeform_local_vault_aes256_v1`) encrypting `lifeform_vault.enc`, `lifeform_auth_session.enc`, and `lifeform_pending_pkce.enc` in `context.filesDir`.
- **iOS (`apps/ios/LifeForm/Core/CryptoKeychainVault.swift`):**
  - Apple `CryptoKit` `AES.GCM` 256-bit key persisted in Keychain (`kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`) sealing `lifeform_vault.sealed`, `lifeform_session.sealed`, and `lifeform_pkce.sealed` with `.completeFileProtection`.

### 1.5 Web PWA & Caching (`apps/web/public/sw.js`)
- `SHELL_CACHE = "lifeform-shell-v1"` caches ONLY `/`, `/index.html`, `/manifest.webmanifest`, `/icons/lifeform-icon.svg`, and `/assets/*` on same-origin GETs.
- Explicitly bypasses `/api/` and `supabase.co` requests so health data and auth tokens are never cached by the service worker.

### 1.6 CI/CD (`.github/workflows/ci.yml`)
- 4 GitHub Actions jobs on push/PR to `main` and `develop`:
  1. `backend` (Ubuntu, Python 3.12, `tesseract-ocr`, `pytest -v`)
  2. `web` (Ubuntu, Node 22, `pnpm`, `typecheck`, `lint`, `test`, `build`)
  3. `android` (Ubuntu, Java 17, Gradle `./gradlew testDebugUnitTest assembleDebug`)
  4. `ios` (macOS, `swift run LifeFormCoreVerify` & `swift test`)

---

## 2. Target Hybrid AWS Architecture & Service Evaluations

| Domain | Current Implementation | Target AWS Option | Architectural Decision & Rationale |
| :--- | :--- | :--- | :--- |
| **Frontend Hosting & CI/CD** | Local Vite build + GitHub Pages/local preview | **AWS Amplify Hosting** | Host `@lifeform/web` (`apps/web/dist`) directly from `VinitSurve/LifeForm` (`main`) via `amplify.yml`, supporting SPA rewrites and custom security headers. Keep PWA shell-only SW caching rules. |
| **Authentication** | Supabase Auth (Google OAuth + PKCE) | **Keep Supabase active; add Cognito adapter** | Do NOT run two incompatible login systems simultaneously in production UI. Implement `AUTH_PROVIDER=supabase \| cognito \| dual` in FastAPI (`auth.py`) and config-driven `authProvider.ts` in Web so Supabase Auth remains 100% operational until Cognito User Pool + Google IdP are manually configured and cut over via `dual` mode. |
| **Relational Database** | Supabase Postgres (`account_preferences` only) | **Amazon RDS PostgreSQL** (over Amplify Data/AppSync) | Standard RDS PostgreSQL (or Amplify-provisioned Postgres if chosen) preserves clean SQL portability, avoids DynamoDB/GraphQL lock-in for relational timelines/provenance/audit metadata, and stores only metadata/preferences/hashes — never plaintext PDFs or raw clinical files. |
| **Cloud Backup & Anatomy CDN** | Local device encrypted bundles; repo static `assets/anatomy/*.glb` | **Private S3 + CloudFront (Anatomy) + Encrypted S3 Backup** | Split into two strictly separated buckets: (1) **Private Encrypted Backup Bucket** (`BlockPublicAcls=true`, SSE-S3/KMS, accepts ONLY `LIFEFORM_ENCRYPTED_BACKUP_V1` envelopes encrypted client-side before upload; passphrases/keys never leave the client), and (2) **Anatomy Static Bucket behind CloudFront** for licensed CC BY 4.0 GLB/glTF progressive streaming without inflating Amplify bundle size. |
| **Compute & OCR / Analytics** | FastAPI (Python 3.12+, Tesseract, NumPy/Pandas/SciPy) | **Retain FastAPI + AWS Lambda for lightweight triggers** | Tesseract OCR + NumPy/Pandas/SciPy stay in FastAPI (container/ECS/App Runner/EC2 when hosted) to avoid cold-start and binary-size limits. Use **AWS Lambda** specifically for lightweight event-driven tasks (e.g., S3 backup object audit indexing without reading encrypted contents). |
| **AI / MedGemma** | `local_grounded` + optional local Ollama `medgemma:2b` | **Retain controlled AI adapter** | Keep existing controlled `ai_adapter.py` architecture (`local_grounded` / Ollama `medgemma:2b`). Do NOT automatically migrate inference to Amazon Bedrock so zero paid API dependency is preserved. |

---

## 3. Security & Privacy Boundaries (Non-Negotiable)

1. **Zero Plaintext Medical Uploads by Default:** The backend S3 backup adapter must validate that any backup envelope matches `LIFEFORM_ENCRYPTED_BACKUP_V1` (containing PBKDF2-SHA256 + AES-256-GCM ciphertext, salt, and IV) before issuing upload presigns or metadata records.
2. **Key Separation:** Passphrases (Web) and hardware keys (Android Keystore / iOS Keychain) remain strictly on user devices and are never transmitted to FastAPI, S3, Lambda, or CloudWatch logs.
3. **Zero Public Medical Buckets:** Cloud backup S3 buckets must enforce all 4 S3 Block Public Access flags and require authenticated user-scoped prefix access (`backups/{user_id}/...`).
4. **No Compliance Overclaiming:** LIFEFORM does **not** claim HIPAA, GDPR, DISHA, or clinical compliance until formal legal, BAA, and independent security audits are completed.
5. **PWA Isolation:** Never cache `/api/`, `cognito-idp`, `s3.*.amazonaws.com`, or `supabase.co` responses in `apps/web/public/sw.js`.
