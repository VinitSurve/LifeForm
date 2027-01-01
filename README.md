# LIFEFORM — Your Body. Your Data. Your Digital Future.

LIFEFORM is a consumer-first, privacy-first personal health digital twin platform combining local-first encrypted health records, deterministic longitudinal analytics, interactive 3D anatomy, and evidence-grounded educational lifestyle exploration on AWS infrastructure.

## Architecture
- **Web (`apps/web`):** React 19, TypeScript, Vite, Tailwind CSS, Zustand, React Router, Three.js / React Three Fiber, Amazon Cognito OAuth 2.0 PKCE, Web Crypto AES-GCM local vault, PWA support hosted via AWS Amplify Hosting.
- **Android (`apps/android`):** Native Kotlin, Jetpack Compose, LIFEFORM design system, Android Keystore AES-GCM storage, Cognito PKCE OAuth (`CognitoOAuthManager`), CameraX, Health Connect architecture, Gradle CLI build.
- **iOS (`apps/ios`):** Native Swift, SwiftUI, Swift Concurrency, CryptoKit + Keychain local storage, Cognito PKCE OAuth (`CognitoOAuthClient`), HealthKit consent/query architecture, SceneKit anatomy viewer.
- **Backend (`backend`):** Python, FastAPI, Pydantic, NumPy/Pandas/SciPy deterministic analytics & What If engine, Tesseract OCR extraction + traceability, Amazon Cognito JWKS JWT verification, Amazon RDS PostgreSQL (`psycopg_pool`), private S3 encrypted cloud backup presigning, controlled local-first AI explanation adapter.
- **Shared Contracts (`packages/contracts`) & AWS Infra (`infra/aws`):** Shared domain validation rules, design tokens, RDS PostgreSQL migrations, least-privilege IAM policies, and AWS Lambda encrypted-backup audit handler.

## Core Principles
1. **Local-First Privacy:** Medical PDFs, lab values, and health measurements stay encrypted locally on device—never uploaded plaintext to cloud storage or public tables; optional cloud backups require `LIFEFORM_ENCRYPTED_BACKUP_V1` client-side encryption before entering private S3.
2. **Evidence Before AI:** Deterministic Python math computes baselines and calculations; AI adapters only explain structured results and never invent numbers or diagnose disease.
3. **Honest Anatomy Labeling:** Generic 3D anatomical models display personalized data overlays without claiming patient-specific anatomical reconstruction from basic vitals.

## Documentation
- [Audit Report](docs/development/AUDIT_REPORT.md)
- [Development Log](docs/development/DEVELOPMENT_LOG.md)
- [Design Tokens](docs/design/DESIGN_TOKENS.md)
- [Anatomy Asset Catalog](docs/anatomy-assets/ASSET_CATALOG.md)
- [Architecture Overview](docs/architecture/ARCHITECTURE.md)
- [Security & Encryption](docs/security/SECURITY_ARCHITECTURE.md)
- [AWS Migration Audit & Setup](docs/AWS_MANUAL_SETUP.md)
- [Supabase Removal Plan](docs/SUPABASE_REMOVAL_PLAN.md)
