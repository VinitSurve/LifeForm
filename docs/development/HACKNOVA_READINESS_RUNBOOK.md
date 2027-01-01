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

## 3. Monitoring & Error Visibility (`$0.00`)

- **API Logs (30-day retention, `$0` within 5 GB Always Free):**  
  `aws logs tail /aws/lambda/lifeform-api --region ap-south-1 --since 30m`
- **Redacted Backup Audit Logs (30-day retention):**  
  `aws logs tail /aws/lambda/lifeform-backup-audit --region ap-south-1 --since 30m`
- **Monthly Spend Guard:**  
  `aws budgets describe-budgets --account-id 821859831844 --query 'Budgets[].{Name:BudgetName,Actual:CalculatedSpend.ActualSpend.Amount}'`

---

## 4. Instant Zero-Risk Rollback Procedures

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
