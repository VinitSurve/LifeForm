# LIFEFORM — Supabase Dependency Audit, Migration & Rollback Plan

**Status:** Executing full migration from Supabase to AWS (Amplify, Amazon Cognito, Amazon RDS PostgreSQL, Amazon S3, CloudFront, App Runner/ECS, AWS Lambda).  
**Constraint:** Zero AWS resources provisioned automatically; the existing Supabase project (`fqbsbqvtfnvjlaaexibr`) and user data are NOT deleted and stay preserved as rollback/backup until AWS verification is complete.

---

## 1. Observed Repository Dependency Inventory (Baseline Commit `c1394e2`)

| Layer | File / Component | Supabase Dependency Observed | Replacement / Removal Action |
| :--- | :--- | :--- | :--- |
| **Web Packages & Build** | `apps/web/package.json`, `pnpm-lock.yaml`, `apps/web/vite.config.ts` | `@supabase/supabase-js` dependency & `supabase` Rollup manual chunk | Remove package via `pnpm remove`; remove `supabase` manualChunk |
| **Web Auth & State** | `apps/web/src/lib/supabase.ts`, `authProvider.ts`, `store/useLifeFormStore.ts`, `App.tsx`, `AuthPage.tsx`, `Layout.tsx`, `RecordsPage.tsx` | `createClient`, `Session`/`User` types, Google OAuth redirect, sign-out, UI labels | Replace with `apps/web/src/lib/cognitoAuth.ts` (PKCE S256, `/oauth2/token`, refresh, `/oauth2/revoke`, `/auth/callback`), clean `AuthSession`/`AuthUser` types |
| **Web PWA & Tests** | `apps/web/public/sw.js`, `tests/integrationContracts.test.ts`, `tests/awsConfig.test.ts` | `supabase.co` SW bypass & assertions; Supabase default config test | Keep AWS bypasses (`amazoncognito.com`, `amazonaws.com`); update tests to verify zero Supabase URLs and Cognito/CloudFront/S3 rules |
| **Backend Auth & Config** | `backend/app/core/config.py`, `backend/app/core/auth.py`, `backend/app/core/database.py` | `supabase_url`, `supabase_jwks_url`, `auth_provider="supabase"`, `verify_supabase_jwt` | Replace with Cognito JWKS (`verify_cognito_jwt`, `RS256`, `iss`, `token_use`, `aud`/`client_id`, `exp`, `sub`) + `psycopg_pool` PostgreSQL pooling |
| **Backend Tests** | `backend/tests/test_e2e_integration.py`, `test_aws_adapters.py` | Supabase issuer URL assertions and fallback test expectations | Update issuer & claims tests to use Cognito RS256 JWKS test tokens |
| **Android** | `apps/android/app/build.gradle.kts`, `AndroidManifest.xml`, `auth/SupabaseOAuthManager.kt`, `ui/LifeFormViewModel.kt`, `ui/screens/Screens.kt`, `test/.../SupabaseOAuthTest.kt` | `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `/auth/v1/*` PKCE endpoints | Replace with `CognitoOAuthManager.kt`, `CognitoOAuthTest.kt`, and `COGNITO_*` BuildConfig fields (`KeystoreCryptoVault` preserved) |
| **iOS** | `apps/ios/LifeForm/Core/SupabaseOAuthClient.swift`, `LifeForm/App/LifeFormRootView.swift`, `Verify/LifeFormCoreVerify.swift`, `LifeFormTests/LifeFormCoreTests.swift`, `LifeFormIOS/Info.plist` | `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `/auth/v1/*` PKCE client | Replace with `CognitoOAuthClient.swift`, `COGNITO_*` Info.plist keys (`CryptoKeychainVault` preserved) |
| **Database & Schema** | `supabase/config.toml`, `supabase/migrations/20270101000000_minimal_account_metadata.sql`, `infra/aws/migrations/001_lifeform_postgres_schema.sql` | `auth.users(id)` FK, Supabase RLS policies, `'supabase'` default `auth_provider` | Remove `supabase/` project config & SQL; finalize AWS RDS schema + `user_profiles`, `identity_mappings`, ownership enforcement, and pooling |
| **Environment, CI & Docs** | `.env.example`, `.github/workflows/ci.yml`, `README.md`, `docs/*` | `VITE_SUPABASE_*`, `SUPABASE_*` vars and architecture prose | Replace with Cognito, RDS PostgreSQL, S3, CloudFront docs and enforce zero-Supabase repo scan in CI |

---

## 2. Cognito User Migration & Identity Preservation Strategy

1. **No Password Hash Copying:** Supabase GoTrue hashes passwords with bcrypt inside `auth.users`, and Amazon Cognito does **not** allow plaintext/incompatible password hash import without custom migration Lambda triggers or re-authentication. LIFEFORM already relies primarily on **Google OAuth**, so password hashes are **never** copied.
2. **Preserving User Identity Across Platforms:**
   - All existing local-first encrypted vaults (Web IndexedDB, Android Keystore, iOS Keychain) and PostgreSQL metadata tables key records by authenticated user ID (`UUID`).
   - Because Amazon Cognito assigns a new Cognito User Pool `sub` (UUID v4) upon first Google federation or user import, we create **`public.identity_mappings`** (`legacy_supabase_user_id UUID UNIQUE`, `cognito_sub UUID PRIMARY KEY`, `email_sha256 CHAR(64)`) in Amazon RDS PostgreSQL.
   - Users migrating from email/password accounts trigger **Cognito Forgot Password / Password Reset** on first sign-in (`FORCE_CHANGE_PASSWORD` / verified email reset flow via [`scripts/migration/export_cognito_import_template.py`](file:///Users/vinit/Vinit/LifeForm/scripts/migration/export_cognito_import_template.py)), while federated Google sign-in users authenticate cleanly via Cognito Google IdP and reconcile their legacy `account_preferences` ID through `identity_mappings` without losing encrypted local vault files.
3. **Never Lose Local Health Data:** Encrypted local device vaults remain untouched on device (`IndexedDB`, `AndroidKeyStore`, `iOS Keychain`) and can always be exported via `LIFEFORM_ENCRYPTED_BACKUP_V1` (`PBKDF2-SHA256` + `AES-256-GCM`) regardless of auth provider cutover.

---

## 3. Safe Cutover & Rollback Strategy

1. **Pre-Cutover Snapshot:** Export read-only `auth.users` IDs/emails and `public.account_preferences` JSON/SQL backup from Supabase before switching DNS/Amplify production env vars (do **not** delete the Supabase project).
2. **Amplify & Backend Deployment:** Provision Cognito User Pool, RDS PostgreSQL (`apply_postgres_schema.sh`), S3 backup bucket (`s3-backup-policy.json` + `s3-backup-bucket-policy.json`), and deploy FastAPI (`App Runner` / `ECS Fargate`) + Amplify Hosting (`main`).
3. **Verification Gate:** Validate Google PKCE login, `/oauth2/token` code exchange, `/oauth2/token` refresh, `/oauth2/revoke` logout, Cognito JWKS verification on FastAPI, PostgreSQL CRUD + cross-tenant isolation, and encrypted S3 backup upload/download/list/delete.
4. **Rollback Plan (If Live AWS Issues Appear During Initial Rollout):**
   - Because commit `c1394e2` retains the working Supabase Auth baseline and Supabase project `fqbsbqvtfnvjlaaexibr` remains un-deleted, rolling back production traffic is an instantaneous Git/Amplify branch pin or rollback to commit `c1394e2` with zero database destruction.
