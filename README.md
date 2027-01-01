# LIFEFORM — Your Body. Your Data. Your Digital Future.

LIFEFORM is a consumer-first, privacy-first personal health digital twin platform combining local-first encrypted health records, deterministic longitudinal analytics, interactive 3D anatomy, and evidence-grounded educational lifestyle exploration.

## Architecture
- **Web (`apps/web`):** React 19, TypeScript, Vite, Tailwind CSS, Zustand, React Router, Three.js / React Three Fiber, Web Crypto AES-GCM local vault, PWA support.
- **Android (`apps/android`):** Native Kotlin, Jetpack Compose, LIFEFORM design system, Android Keystore AES-GCM storage, CameraX, Health Connect architecture, Gradle CLI build.
- **iOS (`apps/ios`):** Native Swift, SwiftUI, Swift Concurrency, CryptoKit + Keychain local storage, HealthKit consent/query architecture, SceneKit/RealityKit anatomy architecture.
- **Backend (`backend`):** Python, FastAPI, Pydantic, NumPy/Pandas/SciPy deterministic analytics & What If engine, Tesseract OCR extraction + traceability, Supabase JWT verification, controlled local-first AI explanation adapter.
- **Shared Contracts (`packages/contracts`) & Supabase (`supabase/`):** Shared domain validation rules, design tokens, and minimal account metadata RLS schema.

## Core Principles
1. **Local-First Privacy:** Medical PDFs, lab values, and health measurements stay encrypted locally on device—never uploaded to Supabase Storage or public tables.
2. **Evidence Before AI:** Deterministic Python math computes baselines and calculations; AI adapters only explain structured results and never invent numbers or diagnose disease.
3. **Honest Anatomy Labeling:** Generic 3D anatomical models display personalized data overlays without claiming patient-specific anatomical reconstruction from basic vitals.

## Documentation
- [Audit Report](docs/development/AUDIT_REPORT.md)
- [Development Log](docs/development/DEVELOPMENT_LOG.md)
- [Design Tokens](docs/design/DESIGN_TOKENS.md)
- [Anatomy Asset Catalog](docs/anatomy-assets/ASSET_CATALOG.md)
- [Architecture Overview](docs/architecture/ARCHITECTURE.md)
- [Security & Encryption](docs/security/SECURITY_ARCHITECTURE.md)
