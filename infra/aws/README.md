# LIFEFORM AWS Infrastructure Templates

Zero resources are auto-provisioned from this directory. All templates require explicit manual setup in the AWS Console (`docs/AWS_MANUAL_SETUP.md`) and explicit runtime environment variables.

## Contents
- `migrations/001_lifeform_postgres_schema.sql`: PostgreSQL-compatible metadata, timeline provenance, extracted observations, baseline snapshots, encrypted backup registry, and hashed audit event tables.
- `iam/s3-backup-policy.json`: Least-privilege backend S3 policy allowing only encrypted (`AES256` / `aws:kms`) writes under `backups/*`.
- `iam/lambda-audit-policy.json`: Least-privilege Lambda execution policy allowing metadata/CloudWatch logging while explicitly denying `s3:GetObject` on encrypted backup blobs.
- `iam/amplify-deploy-policy.json`: Scoped deployment policy for syncing licensed CC BY 4.0 anatomy GLB assets to the separate anatomy bucket + CloudFront invalidation.
- `iam/github-oidc-trust-policy.json`: Keyless GitHub Actions OIDC trust template locked to `repo:VinitSurve/LifeForm:ref:refs/heads/main`.
