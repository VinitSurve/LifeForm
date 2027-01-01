# LIFEFORM — System Architecture Overview

## 1. Multi-Platform Client + Shared Backend Topology
LIFEFORM runs three independent native/web client applications backed by a shared versioned Python FastAPI service (`/api/v1`) and Supabase Auth (identity only):

- **Web (`apps/web`):** React 19, TypeScript, Vite, Tailwind CSS, React Router, Zustand, Three.js / React Three Fiber, Web Crypto AES-256-GCM + IndexedDB encrypted vault, safe offline-shell PWA (`sw.js`).
- **Android (`apps/android`):** Native Kotlin, Jetpack Compose, LIFEFORM Material 3 theme, Android Keystore AES-256-GCM local encrypted storage, CameraX document capture, Health Connect consent/read integration, Google Filament (`gltfio`) native 3D GLB rendering.
- **iOS (`apps/ios`):** Native Swift 5.10/6, SwiftUI, Swift Concurrency, CryptoKit AES-256-GCM + Keychain storage, HealthKit consent/read architecture, SceneKit interactive 3D anatomy architecture.
- **Backend (`backend`):** Python 3.14, FastAPI, Pydantic v2, NumPy, Pandas, SciPy deterministic analytics & What If? simulation engine, Tesseract (`pytesseract`) + `pypdf` local OCR extraction, Supabase Auth JWKS token verification, and a controlled local-first AI explanation adapter (`local_grounded` / optional Ollama `medgemma:2b`).

## 2. Non-Negotiable Boundaries
1. **No Paid API Dependencies:** All OCR, analytics, 3D rendering, and local explanations work without paid LLM, OCR, or asset subscriptions.
2. **Deterministic Math Separated from AI:** Numerical baselines, BMI ratios, regression slopes, and What If? scenario totals are computed deterministically in Python/Kotlin/Swift. LLMs never invent numbers or diagnose disease.
3. **Generic 3D Atlas ≠ Patient-Specific Anatomy:** All 3D organ meshes come from CC BY 4.0 BodyParts3D and display personal metrics as separate overlays.
