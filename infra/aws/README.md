# LIFEFORM AWS Infrastructure Templates

Zero resources are auto-provisioned from this directory. All templates require explicit manual setup in the AWS Console (`docs/AWS_MANUAL_SETUP.md`) and explicit runtime environment variables.

## Contents
- `migrations/001_lifeform_postgres_schema.sql`: PostgreSQL-compatible metadata, timeline provenance, extracted observations, baseline snapshots, encrypted backup registry, and hashed audit event tables.
- `iam/s3-backup-policy.json`: Least-privilege backend S3 IAM policy allowing only encrypted (`AES256` / `aws:kms`) writes under `backups/*`. When SSE-KMS (`S3_BACKUP_KMS_KEY_ID`) is used instead of default SSE-S3 `AES256`, grant `kms:Encrypt`, `kms:Decrypt`, and `kms:GenerateDataKey*` scoped strictly to `<KMS_KEY_ARN>`.
- `iam/s3-backup-bucket-policy.json`: S3 bucket policy denying non-TLS (`aws:SecureTransport == false`) access and unencrypted `s3:PutObject` requests.
- `iam/lambda-audit-policy.json`: Least-privilege Lambda execution policy allowing scoped CloudWatch logging while explicitly denying `s3:GetObject` on encrypted backup blobs.
- `iam/amplify-deploy-policy.json`: Scoped deployment policy for syncing licensed CC BY 4.0 anatomy GLB assets to the separate anatomy bucket + CloudFront invalidation.
- `iam/github-oidc-trust-policy.json`: Keyless GitHub Actions OIDC trust template locked to `repo:VinitSurve/LifeForm:ref:refs/heads/main`.
