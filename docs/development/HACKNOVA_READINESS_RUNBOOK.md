# LIFEFORM HackNova 2027 Readiness & Operations Runbook

**Target Event:** HackNova 2027 (February 6–7, 2027)  
**Production Freeze Rule:** Avoid risky architectural, IAM, auth-provider, or schema changes during the 3 days before the event (**February 3–7, 2027**). Only tested UI/content or critical hotfixes go through PR -> CI -> merge.

---

## 1. Production Endpoints & Quick Health Verification

Run before any demo session:

```bash
# 1. Amplify Gen 3 Frontend & /auth/callback SPA Check
curl -sI https://lifeform.amplify.app/auth/callback | head -n 5

# 2. Anatomy Manifest & GLB Binary Delivery Check
curl -sI https://lifeform.amplify.app/anatomy/manifest.json | head -n 5
curl -sI https://lifeform.amplify.app/anatomy/cardiovascular.glb | head -n 5

# 3. Always-Free FastAPI Lambda Function URL Health & Capabilities
curl -s https://w2vbkddscan2yatte6bozvvihi0ugnqc.lambda-url.ap-south-1.on.aws/api/v1/health
curl -s https://w2vbkddscan2yatte6bozvvihi0ugnqc.lambda-url.ap-south-1.on.aws/api/v1/cloud/status
```

---

## 2. Hackathon Demo Checklist & Synthetic Demo Rules

- Use **synthetic data only** (never personal medical documents) during stage demos:
  1. **Sign In / Offline Vault Mode:** Show Cognito Google/Hosted UI login OR Offline-First AES-256-GCM Local Vault mode.
  2. **3D Digital Twin (`/anatomy`):** Toggle all 8 BodyParts3D (`CC BY 4.0`) systems, inspect organ descriptions cleanly (note generic educational atlas boundary; no false reconstruction claims).
  3. **Lab Upload & OCR (`/records`):** Upload a synthetic PDF lab report; demonstrate unverified OCR extraction (`unverified_ocr`) requiring explicit user confirmation (`user_verified`).
  4. **Analytics & `What If?` (`/simulator`):** Show BMI context + longitudinal trend completeness rule (`>= 3` readings required) + Evidence-based vs Exploratory modes (`sugar_intake` / `daily_walking` with WHO references and `cannot_predict` guardrails).
  5. **Encrypted Cloud Backup (`/profile`):** Demonstrate passphrase-encrypted `LIFEFORM_ENCRYPTED_BACKUP_V1` backup upload, backup list, wipe, and restore.

---

## 3. Verified Security, Continuity & Backup Recovery Status

- **Live Lambda Hardening (`lifeform-api`):** `FunctionURLAllowInvoke` enforces `"Bool": {"lambda:InvokedViaFunctionUrl": "true"}` (verified `implicitDeny` when `false`, HTTP `200` on Function URL); 30-day CloudWatch log retention active on both Lambda log groups (`$0.00`).
- **Rate Limiting & Observability:** Sliding-window per-IP rate limiter (`rate_limit.py`) is **in-memory and isolated per warm Lambda execution environment (instance-local, not global across concurrent Lambda containers)** as an intentional ₹0 design without Redis or DynamoDB write-unit charges. Each instance derives identity from `requestContext.http.sourceIp` / socket peer (never spoofable `X-Forwarded-For` leftmost hops or forged `Authorization` strings), retains active caller quotas when the `4,096`-key memory bound saturates, preserves `CORSMiddleware` headers on `429` responses, and logs route templates (`route`) without query strings or PHI/PII.
- **Chunked Encrypted Backup Recovery (`dynamodb_backup_storage.py`):** Verified UTF-8 byte-bounded generation-scoped multi-chunk persistence (`<= 280 KiB` UTF-8 chunks up to `5 MiB` total), `ConsistentRead=True` across manifest/chunk/delete queries, atomic `#STATE` `TransactWriteItems` fencing against concurrent delete/overwrite races, transparent reader restart across concurrent overwrites, full SHA-256 verification on reassembly, and full orphan-chunk cascade deletion.
- **Dependency Exception (`CVE-2026-137940`):** Confirmed via PyPI (`https://pypi.org/pypi/pillow/json`) that `13.0.0` remains the latest released version with `fix_versions: []`. Documented in `SECURITY_CI_POLICY.md` (`ImageMath` unused; `25 MP` `MAX_IMAGE_PIXELS` guard active).
- **AWS Free Plan & Amplify Continuity Risk:** Account `821859831844` (created `2027-01-01`) runs on the **6-month AWS Free Plan** (`~2027-07-01` expiry — after HackNova Feb 6–7, 2027). Account requires explicit Paid-Plan review before `2027-06-15` to avoid suspension of Always-Free Lambda/DynamoDB/Cognito services; keep `lifeform-zero-cost-guard` (`$1.00/mo`) active.
- **Google OAuth Pre-Demo Check:** Verify `https://ap-south-1o1zmqsmmv.auth.ap-south-1.amazoncognito.com/oauth2/idpresponse` is saved under Authorized Redirect URIs in Google Cloud Console before interactive stage login.

## 4. Monitoring & Error Visibility (`$0.00`)

- **API Logs (30-day retention, `$0` within 5 GB Always Free):**  
  `aws logs tail /aws/lambda/lifeform-api --region ap-south-1 --since 30m`
- **Redacted Backup Audit Logs (30-day retention):**  
  `aws logs tail /aws/lambda/lifeform-backup-audit --region ap-south-1 --since 30m`
- **Monthly Spend Guard:**  
  `aws budgets describe-budgets --account-id 821859831844 --query 'Budgets[].{Name:BudgetName,Actual:CalculatedSpend.ActualSpend.Amount}'`

---

## 5. Instant Zero-Risk Rollback Procedures

### Rollback Web Frontend (Amplify Gen 3)
```bash
aws amplifygen3 deployment list --app lifeform -e production --region eu-north-1
aws amplifygen3 rollback --app lifeform -e production --region eu-north-1
```

### Rollback Backend Lambda (`lifeform-api`)
```bash
# Inspect previous working commit on GitHub and redeploy via OIDC workflow:
git revert <bad_commit_sha> --no-edit && git push origin feat/hotfix-revert
# Or run scripts/deploy_lambda_zero_cost.sh locally from a known-good checkout.
```
