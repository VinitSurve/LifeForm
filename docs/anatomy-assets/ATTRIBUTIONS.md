# LIFEFORM 3D Anatomy Attributions

## Primary Acquired Dataset: Official BodyParts3D (DBCLS)

- **Required Attribution:**  
  `BodyParts3D, © The Database Center for Life Science licensed under CC Attribution 4.0 International`
- **Source URL:** https://dbarchive.biosciencedbc.jp/en/bodyparts3d/download.html
- **License:** Creative Commons Attribution 4.0 International (https://creativecommons.org/licenses/by/4.0/)
- **Scientific Citation:** Mitsuhashi N, Fujieda K, Tamura T, Kawamoto S, Takagi T, Okubo K. "BodyParts3D: 3D structure database for anatomical concepts." *Nucleic Acids Research* 37 (2009): D782–D785.
- **Modifications by LIFEFORM:** Extracted system-level OBJ subsets from `partof_BP3D_4.0_obj_99.zip`, transformed coordinates from millimeters (Z-up, -Y forward) to glTF meters (Y-up, +Z forward), simplified high-polygon meshes with `fast-simplification` for mobile/web performance, assigned system reference colors, and packaged as `.glb` binaries (`scripts/build_anatomy_glb.py`).
- **Dataset Coverage Note:** BodyParts3D 4.0 represents a generic adult reference model (primarily male pelvic reference). It is strictly an educational anatomical reference with personal metric overlays—never a patient-specific reconstruction.
