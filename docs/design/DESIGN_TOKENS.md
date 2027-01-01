# LIFEFORM Design System & Tokens

LIFEFORM adapts Apple's Human Interface Guidelines (clarity, deference, depth, generous whitespace, and restrained semantic color) across **Web**, **Android (Jetpack Compose)**, and **iOS (SwiftUI)** using shared tokens in [`packages/contracts/design-tokens.json`](../../packages/contracts/design-tokens.json).

## Principles
1. **Calm Clinical Clarity:** Neutral light (`#F5F7FA`) and deep slate dark (`#0B1120`) surfaces keep attention on the user's metrics and 3D anatomy rather than decorative chrome.
2. **Semantic Provenance Colors:**
   - **Verified / Measured (`#15803D` / `#4ADE80`)** — User-verified or device-measured values.
   - **Unverified / Extracted (`#B45309` / `#FBBF24`)** — OCR extractions awaiting user confirmation.
   - **Exploratory / Hypothetical (`#0070C0` / `#38BDF8`)** — "What If?" scenarios with explicit uncertainty.
3. **Platform-Native Adaptation:**
   - **Web:** Responsive sidebar + top bar, keyboard focus rings, subtle surface translucency, Three.js / R3F interactive anatomy canvas.
   - **Android:** Edge-to-edge Jetpack Compose, `NavigationBar` + top app bars, Material 3 dynamic role mapping overridden with LIFEFORM tokens, native back handling.
   - **iOS:** SwiftUI `NavigationStack` / `TabView`, native `.sheet` drawers, `Color` light/dark adaptive assets, Dynamic Type scaling, and VoiceOver labels.
