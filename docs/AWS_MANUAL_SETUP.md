# LIFEFORM — AWS Manual Dashboard Setup Checklist

**Critical Rule:** Every step in this document requires manual execution by the project owner in the AWS Management Console. Zero AWS resources have been provisioned automatically, and zero resource IDs, account IDs, or endpoints are invented below.

**Target Region:** `ap-south-1` (Mumbai, India)  
**Cost Protection:** Stay within AWS Free Tier limits and configure Step 1 (AWS Budgets) first before creating any other resource.

---

## Status Legend
- `Not started` — Prerequisites pending or optional step not yet begun.
- `Waiting for user` — Code/templates are ready in the repository; manual AWS Console action required.
- `Configured` — Resource created in AWS Console and environment variables updated locally.
- `Verified` — End-to-end verification command or smoke test passed.

---

## Step 1: Cost Guardrail — AWS Budgets (Do First)
- **Status:** `Waiting for user`
- **Credit Activity Link:** Activity #4 ($20 credit — see `docs/AWS_CREDIT_ACTIVITIES.md`)
- **Console Navigation:** `AWS Console` → `Billing and Cost Management` → `Budgets` → `Create budget`
- **Recommended Resource Name:** `lifeform-zero-spend-alert`
- **Settings:**
  - Budget setup: `Customize (advanced)` or `Use a template (simplified)` → `Zero spend budget` / `Monthly cost budget`.
  - Monthly budgeted amount: `$1.00` (or `Zero spend`).
  - Alert threshold: `80%` and `100%` of budgeted amount + forecasted `100%`.
  - Notification email: Your AWS root/account email.
- **Verification:** Confirm `lifeform-zero-spend-alert` appears with `OK` status in Billing → Budgets.

---

## Step 2: Amazon S3 — Private Encrypted Backup Bucket
- **Status:** `Waiting for user`
- **Console Navigation:** `AWS Console` → `S3` → `Create bucket`
- **Region:** `ap-south-1`
- **Recommended Resource Name:** `lifeform-encrypted-backups-<your-unique-suffix>` (S3 names are globally unique; never name a bucket in a way that reveals user PHI).
- **Required Settings:**
  - Object Ownership: `ACLs disabled (recommended)`
  - Block Public Access: Keep **all 4 checkboxes enabled** (`Block all public access`).
  - Bucket Versioning: `Enabled` (protects encrypted snapshots from accidental overwrite).
  - Default Encryption: `Server-side encryption with Amazon S3 managed keys (SSE-S3)` or `SSE-KMS` (default `AES256` avoids KMS per-request charges on free tier; if choosing SSE-KMS, also grant backend IAM role `kms:GenerateDataKey*` / `kms:Decrypt` scoped to that KMS Key ARN).
  - Bucket Policy (Secure Transport): Apply [s3-backup-bucket-policy.json](file:///Users/vinit/Vinit/LifeForm/infra/aws/iam/s3-backup-bucket-policy.json) (replacing `<BACKUP_BUCKET_NAME>`) so HTTP requests (`aws:SecureTransport == false`) and unencrypted `PutObject` calls are denied at the bucket level.
  - Lifecycle Rule (optional cost guard): Expire noncurrent versions after `30` days.
- **CORS Configuration (Required only for direct browser presigned `PUT`/`GET`):**
  ```json
  [
    {
      "AllowedHeaders": ["*"],
      "AllowedMethods": ["GET", "PUT", "HEAD"],
      "AllowedOrigins": ["http://localhost:5173", "http://127.0.0.1:5173"],
      "ExposeHeaders": ["ETag"],
      "MaxAgeSeconds": 3000
    }
  ]
  ```
  *(Add your Amplify production URL `https://main.<app-id>.amplifyapp.com` after Step 6.)*
- **Required Environment Variables (`backend/.env`, never commit):**
  - `LIFEFORM_AWS_REGION=ap-south-1`
  - `LIFEFORM_S3_BACKUP_BUCKET=<your-backup-bucket-name>`
  - `LIFEFORM_STORAGE_PROVIDER=s3_encrypted_backup`
- **Verification:** Confirm `aws s3api get-public-access-block --bucket <bucket>` shows all 4 flags `true` and test `/api/v1/cloud/status` locally.

---

## Step 3: Amazon S3 + CloudFront — Public Licensed 3D Anatomy Assets (Optional CDN)
- **Status:** `Not started`
- **Console Navigation:**
  1. `S3` → `Create bucket` (`ap-south-1`, recommended name: `lifeform-anatomy-assets-<suffix>`).
  2. Keep `Block all public access` **ENABLED** on S3 and use CloudFront **Origin Access Control (OAC)** so S3 itself stays private.
  3. `CloudFront` → `Create distribution` → select the anatomy S3 bucket + OAC → `HTTPS only` → `Compress objects automatically`.
- **Upload Command (After setup, parameterized script):**
  ```bash
  S3_ANATOMY_BUCKET=<your-anatomy-bucket> AWS_REGION=ap-south-1 ./scripts/aws/sync_anatomy_s3.sh
  ```
- **Required Environment Variables:**
  - `LIFEFORM_S3_ANATOMY_BUCKET=<your-anatomy-bucket-name>`
  - `LIFEFORM_CLOUDFRONT_ANATOMY_DOMAIN=<your-distribution-domain>.cloudfront.net`
  - `VITE_ANATOMY_CDN_URL=https://<your-distribution-domain>.cloudfront.net`
- **Verification:** Confirm `GET https://<cloudfront-domain>/anatomy/manifest.json` returns `200 OK` while direct S3 object URL returns `403 AccessDenied`.

---

## Step 4: IAM Least-Privilege Policies & Roles
- **Status:** `Waiting for user`
- **Templates Ready in Repo:**
  - `infra/aws/iam/s3-backup-policy.json`
  - `infra/aws/iam/lambda-audit-policy.json`
  - `infra/aws/iam/amplify-deploy-policy.json`
  - `infra/aws/iam/github-oidc-trust-policy.json`
- **Console Navigation:** `IAM` → `Policies` → `Create policy` → `JSON` (replace `<ACCOUNT_ID>`, `<REGION>`, and `<BUCKET_NAME>` placeholders).
- **Recommended Names:**
  - Policy: `LifeFormBackendBackupS3Policy` (scoped exclusively to `backups/*` in the private backup bucket).
  - Lambda Execution Role: `LifeFormBackupAuditLambdaRole` (managed `AWSLambdaBasicExecutionRole` + `lambda-audit-policy.json`).
  - Backend Runtime Role/User: Never commit long-lived access keys; prefer IAM Roles / GitHub OIDC (`token.actions.githubusercontent.com`) or short-lived SSO credentials locally.
- **Verification:** Run `IAM Policy Simulator` on `LifeFormBackendBackupS3Policy` confirming `s3:ListAllMyBuckets` and cross-bucket `GetObject` are `Denied`.

---

## Step 5: Amazon RDS PostgreSQL (Metadata, Timeline Provenance & Audit Events)
- **Status:** `Waiting for user`
- **Credit Activity Link:** Activity #6 ($20 credit — see `docs/AWS_CREDIT_ACTIVITIES.md`)
- **Console Navigation:** `RDS` → `Create database`
- **Region:** `ap-south-1`
- **Recommended Settings (Free Tier Eligible):**
  - Engine: `PostgreSQL` (16.x)
  - Template: `Free tier`
  - DB instance identifier: `lifeform-postgres-dev`
  - Master username: `lifeform_admin` (use `Manage master credentials` in Secrets Manager or local secret never committed to Git)
  - Instance configuration: `db.t3.micro` or `db.t4g.micro` (Free Tier)
  - Storage: `20 GiB` GP2/GP3, disable storage autoscaling cap overflow or set maximum `20 GiB`.
  - Connectivity: VPC default, **Public access = No** for production (temporarily restrict to your IPv4 `/32` in Security Group inbound port `5432` only if running schema migration from your laptop, then revoke!).
  - Encryption: Enable RDS encryption at rest.
  - Database name (Additional configuration): `lifeform`
- **Schema Migration Script (Ready Locally):**
  ```bash
  DATABASE_URL="postgresql://lifeform_admin:<password>@<rds-endpoint>:5432/lifeform?sslmode=require" \
    ./scripts/aws/apply_postgres_schema.sh
  ```
- **Required Environment Variables (`backend/.env`):**
  - `LIFEFORM_DATABASE_URL=postgresql://...`
- **Cleanup / Cost Guard:** Stop or delete `lifeform-postgres-dev` after evaluation if not actively running the backend, or track Free Tier 750 hours/month limit.
- **Verification:** Authenticated `GET /api/v1/cloud/diagnostics` returns `"database": {"configured": true, "reachable": true}` (unauthenticated `GET /api/v1/cloud/status` returns only config readiness flags without DB hostnames).

---

## Step 6: AWS Amplify Hosting — Web Frontend (`apps/web`)
- **Status:** `Waiting for user`
- **Credit Activity Link:** Activity #1 ($20 credit — see `docs/AWS_CREDIT_ACTIVITIES.md`)
- **Console Navigation:** `AWS Amplify` → `Create new app` → `GitHub`
- **Settings:**
  - Repository: `VinitSurve/LifeForm`
  - Branch: `main`
  - App name: `lifeform-web`
  - Monorepo root: Enabled → build spec uses `amplify.yml` at repository root (or select `apps/web`).
  - Build Settings: Repository includes `amplify.yml` configured for `pnpm --filter @lifeform/web build` outputting `apps/web/dist`.
- **Environment Variables in Amplify Console:**
  - `VITE_AUTH_PROVIDER=supabase` (keep Supabase working until Step 7 cutover)
  - `VITE_SUPABASE_URL=https://fqbsbqvtfnvjlaaexibr.supabase.co`
  - `VITE_SUPABASE_PUBLISHABLE_KEY=<your-publishable-key>`
  - `VITE_API_BASE_URL=<your-deployed-fastapi-https-url>/api/v1` (leave unset or localhost only for local dev)
- **Custom Headers / SPA Rewrite:**
  - Rewrites and redirects: `</^[^.]+$|\.(?!(css|gif|ico|jpg|js|png|txt|svg|woff|woff2|ttf|map|json|glb|gltf|webmanifest)$)([^.]+$)/>` → `/index.html` (`200 Rewrite`).
- **Verification:** Confirm Amplify build succeeds, `manifest.webmanifest` loads with `200`, and `/sw.js` does not cache `/api/` requests.

---

## Step 7: Amazon Cognito User Pool (Optional Auth Cutover — Keep Supabase Working First)
- **Status:** `Not started`
- **Console Navigation:** `Amazon Cognito` → `User pools` → `Create user pool`
- **Region:** `ap-south-1`
- **Recommended Name:** `lifeform-users-pool`
- **Required Settings:**
  - Authentication providers: Email + federated **Google** (reuse/add your Google Cloud OAuth Web client ID & secret directly in Cognito — never commit `client_secret_*.json`).
  - App client: Public client (no client secret for SPA/mobile PKCE!), `Authorization code grant` enabled, `OAuth 2.0 scopes`: `openid`, `email`, `profile`.
  - Allowed callback URLs:
    - `http://localhost:5173/auth/callback`
    - `http://127.0.0.1:5173/auth/callback`
    - `https://main.<amplify-app-id>.amplifyapp.com/auth/callback`
    - `lifeform://auth/callback` (Android & iOS PKCE deep link)
  - Allowed sign-out URLs: Same origins without `/auth/callback`.
- **Safe Zero-Downtime Cutover Sequence (Not active yet — Supabase remains active):**
  1. Set backend `AUTH_PROVIDER=dual` first (accepts **both** valid Supabase JWTs and Cognito JWTs simultaneously).
  2. Note **ID-Token vs Access-Token Claim Contract:** FastAPI [`verify_cognito_jwt`](file:///Users/vinit/Vinit/LifeForm/backend/app/core/auth.py) accepts Cognito ID tokens (`token_use="id"`, `aud=<client_id>`, includes `email`) and Cognito Access tokens (`token_use="access"`, `client_id=<client_id>`, `email` omitted by Cognito unless queried from `/oauth2/userInfo`). Send Cognito ID tokens (or enrich profile from `/oauth2/userInfo`) when downstream endpoints expect `user.email`.
  3. Test Cognito login on staging/local Web after implementing `/auth/callback` code exchange (`VITE_AUTH_PROVIDER=cognito`, `VITE_COGNITO_DOMAIN`, `VITE_COGNITO_CLIENT_ID`, `VITE_COGNITO_REGION=ap-south-1`).
  4. Update Android & iOS OAuth endpoints only after Web/backend Cognito round-trip passes.
- **Verification:** FastAPI `backend/tests/test_aws_adapters.py` validates Cognito `RS256` JWKS verification (`id` and `access` token claim paths) and `dual` mode; live Cognito login awaits manual User Pool creation.

---

## Step 8: AWS Lambda — Lightweight Encrypted Backup Audit Handler
- **Status:** `Waiting for user`
- **Credit Activity Link:** Activity #5 ($20 credit — see `docs/AWS_CREDIT_ACTIVITIES.md`)
- **Code Ready in Repo:** `backend/lambdas/backup_audit_handler.py`
- **Console Navigation:** `AWS Lambda` → `Create function` → `Author from scratch`
- **Settings:**
  - Function name: `lifeform-backup-audit-handler`
  - Runtime: `Python 3.12` (or `3.13`)
  - Architecture: `arm64` (Graviton — lower cost & matches Apple Silicon testing)
  - Execution role: `LifeFormBackupAuditLambdaRole` (from Step 4)
  - Environment Variables: `LIFEFORM_ENV=prod` (never log S3 object bodies)
  - Trigger: S3 `ObjectCreated:*` and `ObjectRemoved:*` on `lifeform-encrypted-backups-<suffix>` with prefix `backups/`.
  - Optional Function URL (`Auth type: AWS_IAM` or signed test route if evaluating Activity #5, then restrict/remove public URL immediately after test).
- **Package & Deploy Script:**
  ```bash
  LAMBDA_FUNCTION_NAME=lifeform-backup-audit-handler AWS_REGION=ap-south-1 \
    ./scripts/aws/deploy_backend_lambda.sh
  ```
- **Verification:** Upload an encrypted backup object test key via S3 Console or invoke Lambda with a sample S3 event JSON and verify CloudWatch logs contain **only** object key hash, user prefix, and timestamp (never ciphertext or filenames containing PII).

---

## Step 9: Post-Migration Cleanup & Cost Control Checklist
- [ ] (`Not started`) Delete temporary RDS `lifeform-postgres-dev` instance or automated snapshots if pausing cloud testing.
- [ ] (`Not started`) Remove any temporary EC2 evaluation instances created solely for credit exploration (ensure EBS volumes are also deleted).
- [ ] (`Not started`) Verify S3 lifecycle rule deletes incomplete multipart uploads after 7 days.
- [ ] (`Not started`) Confirm AWS Billing Dashboard shows `$0.00` unexpected spend and Budget alert `lifeform-zero-spend-alert` remains active.
