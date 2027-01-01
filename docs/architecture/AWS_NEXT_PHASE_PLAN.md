# LIFEFORM — Next-Phase AWS Infrastructure & Cost Sustainability Plan

**Inspection Timestamp:** `2027-01-01T17:37Z` (Account `821859831844`, `ap-south-1` & `eu-north-1`)  
**Policy:** Target **₹0/month recurring cost**, zero promotional-credit illusions, preserve all existing users and resources, NO unapproved AWS modifications.

---

## 1. Live Verified AWS Resource Health

All currently deployed resources were inspected read-only via AWS CLI (`2027-01-01`):

| Resource | Region | Verified Live State | Notes & Observed Settings |
| :--- | :--- | :--- | :--- |
| **AWS Amplify Gen 3 (`lifeform`)** | `eu-north-1` | **HEALTHY (`HTTP 200`)** | Active deployment `75fx7ldy4b` at `https://lifeform.amplify.app` (`apps/web`, `dist/`). `Firewall: Secured by default`. Serves SPA routes (`/auth/callback` 200) and `8.8 MB` GLB anatomy files cleanly. |
| **Amazon Cognito (`ap-south-1_O1zMQSmmV`)** | `ap-south-1` | **HEALTHY (`ACTIVE`)** | Tier: `ESSENTIALS`. `DeletionProtection: ACTIVE`. Client: `4kuibp41d3pn7enca22j0ioebu` (PKCE code flow, no secret). Google IdP attached. 1 user preserved (`survevinit56@gmail.com`). |
| **AWS Lambda (`lifeform-api`)** | `ap-south-1` | **HEALTHY (`HTTP 200`)** | `python3.12`, `arm64`, `512 MB`, `30s` timeout. Function URL `https://w2vbkddscan2yatte6bozvvihi0ugnqc.lambda-url.ap-south-1.on.aws/`. |
| **AWS Lambda (`lifeform-backup-audit`)** | `ap-south-1` | **HEALTHY (`Active`)** | `python3.12`, `arm64`, `128 MB`, `10s` timeout. Receives hashed metadata audit events only. |
| **DynamoDB (`lifeform-account-data`)** | `ap-south-1` | **ACTIVE** | `5 RCU / 5 WCU` provisioned (`AWS owned` default encryption at rest, `PITR: DISABLED`, `0` test residual items). |
| **DynamoDB (`lifeform-encrypted-backups`)** | `ap-south-1` | **ACTIVE** | `5 RCU / 5 WCU` provisioned (`AWS owned` default encryption at rest, `PITR: DISABLED`, `0` test residual items). Combined account DB throughput: `10 RCU / 10 WCU` (`<= 25` Always Free cap). |
| **IAM OIDC & Roles** | Global | **ACTIVE** | `token.actions.githubusercontent.com` OIDC + `lifeform-lambda-api-role`, `lifeform-lambda-backup-audit-role`, `lifeform-github-actions-deploy-role`. |
| **AWS Budgets (`lifeform-zero-cost-guard`)** | `us-east-1` | **HEALTHY (`$0.00 spend`)** | Monthly `$1.00 USD` budget alert (`80% actual`, `100% forecasted`) to `survevinit56@gmail.com`. |

---

## 2. Account Plan, 6-Month Free Plan Expiry & Cost Sustainability Analysis

Based on live `aws account get-account-information`, service errors (`SubscriptionRequiredException` on `apprunner` and `billingconductor`), and official AWS documentation ([AWS Free Tier FAQs](https://aws.amazon.com/free/free-tier-faqs/), [Free Plan docs](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html), [Amplify pricing](https://aws.amazon.com/amplify/pricing/), [Cognito pricing](https://aws.amazon.com/cognito/pricing/)):

1. **Current Account Plan:** Account `821859831844` was created on **`2027-01-01T13:55:14Z`** on the **AWS Free Plan**.
2. **Critical Expiry Finding (`~2027-07-01`):**
   - An AWS Free Plan account remains active for **up to 6 months** (`~2027-07-01`) or until introductory credits are exhausted, whichever comes first.
   - **When the Free Plan expires, AWS suspends the account and blocks access to ALL services—even Always Free services (Lambda, DynamoDB, Cognito)!** Data is retained for a **90-day grace period** and then permanently deleted unless the account is upgraded to a **Paid Plan** (standard pay-as-you-go billing).
3. **Always Free Continuity (Once Upgraded to Paid Plan Within Caps):**
   - **AWS Lambda (`lifeform-api`, `lifeform-backup-audit`):** `1,000,000` requests/mo + `400,000 GB-sec/mo` Always Free **indefinitely** (`$0.00/mo` within cap; Function URL adds `$0`).
   - **Amazon DynamoDB (`lifeform-account-data` + `lifeform-encrypted-backups`):** `25 GB` storage + `25 RCU` + `25 WCU` Always Free **indefinitely** (our `10 RCU / 10 WCU` stays `$0.00/mo`).
   - **Amazon Cognito (`ap-south-1_O1zMQSmmV`):** First `10,000 MAUs/mo` free on Lite & Essentials tiers **indefinitely** (`$0.00/mo` under 10k MAUs; **note:** overage beyond 10k MAUs is `$0.015/MAU` on `ESSENTIALS` vs `$0.0055/MAU` on `LITE`).
   - **AWS CloudWatch Logs:** `5 GB` ingestion + `5 GB` archiving/mo Always Free.
   - **AWS Budgets:** First 2 budgets free forever.
4. **Services That Would Become Chargeable / Need Verification (Unknown / Watchlist Items):**
   - **AWS Amplify Gen 3 (`amplifygen3`) Hosting Pricing:** AWS Amplify's documented flat-rate **Basic Plan (`$0/month`)** caps usage (`5 vCPU-hrs`, `100 GB` transfer, `1M` requests) rather than billing overages. However, `lifeform` runs on the `amplifygen3` namespace (`2025-09-18`); verify in Billing Console whether `amplifygen3` stays capped at `$0` after transitioning out of the Free Plan before `2027-07-01`.
   - **CloudWatch Logs Retention (`null` currently):** Both `/aws/lambda/lifeform-api` and `/aws/lambda/lifeform-backup-audit` have infinite log retention (`null`). Must set `14` or `30` days retention so archived log volume never creeps above `5 GB`.
   - **Aurora DSQL / App Runner / RDS / EC2:** Aurora DSQL returned `ValidationException` on this Free Plan account; App Runner returned `SubscriptionRequiredException`; EC2/RDS become paid immediately after credits (`~$5.44–$17.95+/mo`). Do **NOT** provision them under our ₹0 rule.
   - **Cost Explorer (`ce get-cost-and-usage`):** Currently returns `DataUnavailableException` (account created today; check again after 24–48h of metrics ingestion).

---

## 3. Audit Findings & Ordered Next-Phase Implementation Plan

> **Important:** Do **NOT** execute AWS infrastructure changes below until explicitly approved by the project owner.

### Priority 1 — AWS Security Hardening (`$0.00` Always Free)
- **Finding [HIGH]:** `aws lambda get-policy --function-name lifeform-api` shows statement `FunctionURLAllowInvoke` allows `lambda:InvokeFunction` for `Principal: *` **without** the `lambda:InvokedViaFunctionUrl: true` condition.
  - **Proposed Fix:** Replace `FunctionURLAllowInvoke` with `--invoked-via-function-url` (or `Condition: {"Bool": {"lambda:InvokedViaFunctionUrl": "true"}}`) so external principals cannot invoke Lambda directly outside HTTPS Function URLs.
  - **Rollback:** Re-run `aws lambda remove-permission` + `add-permission` if needed. **Cost:** `$0.00`.
- **Finding [MEDIUM]:** CloudWatch log groups `/aws/lambda/lifeform-api` and `/aws/lambda/lifeform-backup-audit` have `retentionInDays: null` (never expire).
  - **Proposed Fix:** `aws logs put-retention-policy --retention-in-days 30` on both log groups.
  - **Rollback:** `aws logs delete-retention-policy`. **Cost:** `$0.00` (prevents exceeding 5 GB free cap).
- **Google OAuth Redirect URI Completion (User Google Cloud Console):** Add `https://ap-south-1o1zmqsmmv.auth.ap-south-1.amazoncognito.com/oauth2/idpresponse` in Google Cloud Console Authorized Redirect URIs (inspected `client_secret_*.json` had `redirect_uris: null`).
- **CloudTrail Coverage:** `trailList` is empty (`[]`). Rely on free 90-day **CloudTrail Event History** for management events rather than creating an S3 data trail (which risks post-12-month S3 charges).

### Priority 2 — Data Resilience & Removing the `350 KiB` Encrypted Backup Cap (`$0.00`)
- **Current Limit:** `lifeform-encrypted-backups` uses single-item DynamoDB storage capped at `350 KiB` (DynamoDB hard limit is `400 KiB` per item), and `PITR` is disabled (`$0.20/GB-mo` paid feature).
- **Next Code Change (Repo PR first, `$0` AWS cost):**
  1. Add deterministic **chunked DynamoDB backup storage** for `LIFEFORM_ENCRYPTED_BACKUP_V1` bundles `> 300 KiB` (manifest item `SK = backup_id` + chunk items `SK = backup_id#CHUNK#0001..N` with per-chunk SHA-256 verification), raising practical encrypted backup capacity to several MiB inside `25 GB` Always Free DynamoDB without S3.
  2. Run automated synthetic **backup-export -> wipe -> restore -> decrypt** verification tests on CI and against staging test user.
  3. Document manual user-triggered **local `.json` encrypted export recovery procedure** as primary off-cloud disaster recovery (`$0`).

### Priority 3 — Backend Performance, Error Handling & OCR Coverage (`$0.00`)
- Measure `lifeform-api` cold start latency and `512 MB` max memory usage in CloudWatch `REPORT` logs (optimize import time and keep zip `< 16 MB`).
- Add structured error classification metrics in logs (`error_code`, `status_code`, latency `ms`—never PHI/PII or filenames).
- Add **optional browser-side `tesseract.js` WebAssembly OCR** in `apps/web` when `lifeform-api` returns `ocr_engine: "tesseract_unavailable"` for raster images, keeping image PHI 100% on-device while Lambda continues parsing PDFs via `pypdf` at `$0`.

### Priority 4 — Frontend & Cross-Platform Mobile End-to-End Verification (`$0.00`)
- Execute interactive browser sign-in (`Google` + `Cognito Hosted UI` as `survevinit56@gmail.com`) once Google Cloud Console redirect URI is confirmed.
- Verify Android APK on physical Redmi device over ADB (PKCE sign-in, Keystore encryption vault, Health Connect flow, `lifeform://auth/callback`, live Lambda sync).
- Complete iOS Simulator build & verification in `xcodebuild` once Xcode finishes installation.

### Priority 5 — Pre-`2027-07-01` Free Plan Continuity Decision (`User Approval Required`)
- Set calendar reminder for **`2027-06-15`** (2 weeks before 6-month Free Plan expiry).
- Decide before `2027-07-01` whether to transition Account `821859831844` to a Paid Plan strictly limited to Always-Free resources (`Lambda` + `DynamoDB` + `Cognito <10k MAU` + `Amplify Basic $0`), keeping `$1.00` Budget alert active and verifying zero chargeable add-ons.
