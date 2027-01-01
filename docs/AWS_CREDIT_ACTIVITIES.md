# LIFEFORM — AWS Free Tier Credit Activities Tracker

**Policy:** Never count a reward credit as earned until confirmed directly on the **AWS Console → Billing and Cost Management → Credits** page. Zero actions below have been triggered automatically.

**Program Mechanics (Official AWS Free Tier Credit Structure):**
- **Sign-up credit:** `$100` upon eligible new AWS account creation.
- **Activity credits:** Up to `$100` additional credit across the **7 Explore AWS activities** below (`$20` per completed activity, **capped at 5 activities max** = `$100`).
- **Total potential credit pool:** `$200` (`$100` sign-up + max 5 × `$20` = `$100`).
- **Account plan rule:** Completing tasks on the AWS Free Plan vs Paid Plan follows current AWS account tier eligibility rules; check the *Explore AWS* dashboard widget in your account before starting.

---

## Priority Order for LIFEFORM

We prioritize the **5 activities that directly serve LIFEFORM's target architecture** first:

| Priority | Activity | Reward | Direct Relevance to LIFEFORM | Dependencies | Cleanup Required After Verification | Confirmation Status |
| :---: | :--- | :---: | :--- | :--- | :--- | :---: |
| **1** | **Create a cost budget with AWS Budgets** | **$20** | Essential spend guardrail before provisioning any cloud services | None (Billing Console) | None — keep `$1` / zero-spend alert permanently enabled | `Not confirmed` |
| **2** | **Deploy a full-stack web app with AWS Amplify** | **$20** | Directly hosts `@lifeform/web` (`apps/web`) from `VinitSurve/LifeForm` via `amplify.yml` | GitHub repo connection | Verify unused preview branches are not left deployed | `Not confirmed` |
| **3** | **Create an Amazon RDS database** | **$20** | Evaluates PostgreSQL metadata & timeline schema (`001_lifeform_postgres_schema.sql`) | VPC/Security Group, Step 1 budget | Stop or delete `db.t3.micro` / `db.t4g.micro` instance + manual snapshots if pausing dev beyond Free Tier hours | `Not confirmed` |
| **4** | **Create a web app with AWS Lambda** | **$20** | Evaluates `lifeform-backup-audit-handler` (`backend/lambdas/backup_audit_handler.py`) | IAM role (`LifeFormBackupAuditLambdaRole`) | Delete temporary public Function URL if created solely for test, leaving S3 trigger only | `Not confirmed` |
| **5** | **Use a foundational model in Amazon Bedrock playground** *(OR Launch EC2)* | **$20** | Low-cost sandbox test for **non-PII** synthetic prompt safety only; keep `medgemma:2b` / `local_grounded` as production default | Model access enablement in supported region (or EC2 SSH keypair) | If Bedrock: use minimal synthetic prompt tokens only. If EC2: **immediately terminate instance + delete EBS volumes & Elastic IPs** | `Not confirmed` |

---

## All 7 AWS Free Tier Credit Activities (Complete Reference)

| # | Official Activity | Reward | Eligibility / Key Steps | Cleanup & Cost Risk | Included in LIFEFORM Top 5? | Earned Status (Billing Credits) |
| :-: | :--- | :---: | :--- | :--- | :---: | :---: |
| 1 | **Deploy a full-stack web app with AWS Amplify** | $20 | Connect GitHub repo `VinitSurve/LifeForm`, build `apps/web`, visit live Amplify URL | Very low cost risk on Free Tier; clean up unused branches | **Yes (Priority #2)** | `Not confirmed` |
| 2 | **Launch an EC2 instance and terminate it** | $20 | Launch Free Tier `t2.micro` / `t3.micro` Linux instance, then **terminate** inside same session | **Must terminate EC2 + check EBS volume deletion** so billing stops | Fallback if skipping #3 | `Not confirmed` |
| 3 | **Use a foundational model in Amazon Bedrock playground** | $20 | Open Bedrock Text/Chat playground, invoke a supported foundation model with non-sensitive prompt | Pay-per-token (micro-cents for 1 short test); **never paste health data** | **Yes (Priority #5)** | `Not confirmed` |
| 4 | **Create a cost budget with AWS Budgets** | $20 | Create Monthly Cost / Zero-Spend budget (`lifeform-zero-spend-alert`) with email alert | Zero ongoing cost; keeps account protected | **Yes (Priority #1)** | `Not confirmed` |
| 5 | **Create a web app with AWS Lambda** | $20 | Create Lambda function (`Python 3.12`), test Function URL or trigger | 1M requests/month Free Tier; remove open Function URL after test if unused | **Yes (Priority #4)** | `Not confirmed` |
| 6 | **Create an Amazon RDS database** | $20 | Provision Free Tier PostgreSQL (`db.t3.micro` / `db.t4g.micro`, 20 GiB) | High hourly cost if scaled up or left past 750h/mo; delete/stop when idle | **Yes (Priority #3)** | `Not confirmed` |
| 7 | **Create a table with Amazon DynamoDB** | $20 | Create a DynamoDB table with On-Demand / Free Tier capacity | Minimal cost if empty, **but LIFEFORM intentionally uses PostgreSQL** — do not migrate relational health schema here | Optional backup only (if needed to reach 5/7 cap; delete table immediately after credit posts) | `Not confirmed` |

---

## Strict Rules for Credit Tracking
1. **5-Activity Cap:** Once AWS Billing Credits confirms `5 × $20 = $100` in activity credits (plus `$100` sign-up credit), additional activities earn `$0` extra credit.
2. **Never Use Real Medical Data:** When running the Bedrock playground or Lambda/RDS evaluation tests, use strictly synthetic strings (never private PDFs or real lab numbers).
3. **Always Verify in Billing Console:** An activity is only marked `Confirmed` after checking `Billing and Cost Management` → `Credits`.
