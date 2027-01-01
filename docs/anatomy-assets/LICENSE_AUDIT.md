# LIFEFORM 3D Anatomy License Audit (All 14 Sources)

**Audit Date:** 2027-01-01  
**Policy:** Commercial-safe, redistributable, free-only assets. Zero paid, restricted, or ambiguous non-commercial assets in distributable builds.

| # | Source | Inspected URL | Licensing Terms Observed | Acquisition Decision |
| :- | :--- | :--- | :--- | :--- |
| 1 | **Anatomy 3D Atlas** | https://anatomy3datlas.com/ | Proprietary commercial mobile/desktop app (`SoftwareApplication`); no open redistributable 3D source archive | **Excluded** (proprietary app) |
| 2 | **VOKA** | https://voka.io/ | Commercial medical 3D platform with proprietary Terms of Use | **Excluded** (commercial/proprietary) |
| 3 | **Meshy** | https://www.meshy.ai/ | AI 3D generator (`HTTP 403` on automated fetch; plan-dependent commercial terms & non-medical AI geometry) | **Excluded** (not medically validated; plan terms) |
| 4 | **CGTrader** | https://www.cgtrader.com/3d-models?keywords=human%20anatomy | Per-listing marketplace; mixed paid & royalty-free/editorial licenses | **Excluded** (mixed marketplace rights) |
| 5 | **Open3DModel (AnatomyTOOL)** | https://www.anatomytool.org/open3dmodel | University-based **CC BY-SA 4.0** (share-alike) with non-commercial context noted on site & login-gated downloads | **Excluded from distributable build** (SA/NC risk) |
| 6 | **Sketchfab** | https://sketchfab.com/search?features=downloadable&q=human%20anatomy&type=models | Mixed per-model licenses (`CC BY`, `CC BY-NC`, Standard); requires API auth for zip download | **Deferred** (BodyParts3D CC BY 4.0 covers core systems cleanly) |
| 7 | **BodyParts3D GitHub / Z-Anatomy** | https://github.com/Z-Anatomy/Models-of-human-anatomy | Points to Z-LICENSE; bundles derived BodyParts3D + third-party meshes | **Excluded** (see #9 NC/SA third-party items) |
| 8 | **Official BodyParts3D (DBCLS)** | https://dbarchive.biosciencedbc.jp/en/bodyparts3d/download.html | **Creative Commons Attribution 4.0 International (CC BY 4.0)** (`partof_BP3D_4.0_obj_99.zip`) | **ACQUIRED & INTEGRATED** (all 8 systems) |
| 9 | **Z-Anatomy (Unity repo)** | https://github.com/Z-Anatomy/Unity-app_Z-Anatomy | Overall CC BY-SA 4.0, **but** upstream bundle includes `CC-BY-NC-SA 4.0` inner ear (Dundee) & `CC-BY-NC 4.0` kidney (`lissiecowley`) per Open Anatomy Atlas audit | **Excluded from distributable build** (contains NC components & SA terms) |
| 10 | **NIH 3D** | https://3d.nih.gov/ | Mixed public-domain / CC BY / per-submission licenses (`about` / Next.js catalog) | **Cataloged**; core systems already fulfilled by BodyParts3D CC BY 4.0 |
| 11 | **Open Anatomy Atlas** | https://github.com/CognitionLabSNUC/open-anatomy-atlas | Code is **MIT**; downloads BodyParts3D (CC BY 4.0) at runtime & flags Z-Anatomy NC components | **Methodology referenced**; code license MIT verified |
| 12 | **AnatomyTOOL Open3DModel** | https://www.anatomytool.org/open3dmodel | Same source as #5; CC BY-SA 4.0, non-commercial university context | **Excluded** (same as #5) |
| 13 | **Anatomia Aperta 3D** | https://anatomiaaperta.org/atlas/ | Models licensed under **CC BY-SA 4.0** derived from BodyParts3D + Z-Anatomy | **Excluded from distributable build** (CC BY-SA 4.0 share-alike) |
| 14 | **Sketchfab Z-Anatomy models** | https://sketchfab.com/search?features=downloadable&q=Z-Anatomy&type=models | Derivative Z-Anatomy uploads carrying CC BY-SA 4.0 / NC terms | **Excluded** (same upstream licensing constraints) |
