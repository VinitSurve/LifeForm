"""Build optimized, CC BY 4.0 licensed GLB anatomy assets from Official BodyParts3D."""

import hashlib
import io
import json
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import fast_simplification
import numpy as np
import trimesh

REPO_ROOT = Path(__file__).resolve().parents[1]
STAGING = REPO_ROOT / "assets" / "anatomy" / "staging"
ZIP_PATH = STAGING / "partof_BP3D_4.0_obj_99.zip"
PARTS_TXT = STAGING / "partof_parts_list_e.txt"
ELEMS_TXT = STAGING / "partof_element_parts.txt"
GLB_OUT = REPO_ROOT / "assets" / "anatomy" / "glb"
WEB_ANATOMY_OUT = REPO_ROOT / "apps" / "web" / "public" / "anatomy"
MANIFEST_PATH = REPO_ROOT / "assets" / "anatomy" / "manifest.json"

# Target organs per body system mapped to verified FMA IDs in BodyParts3D 4.0 (CC BY 4.0)
SYSTEM_ORGANS = {
    "cardiovascular": {
        "color": [200, 62, 68, 255],
        "description": "Heart and major arterial conduits circulating oxygenated blood and nutrients.",
        "organs": [
            ("FMA7088", "Heart", "Pumps oxygenated blood via systemic circulation and deoxygenated blood to the lungs."),
            ("FMA3734", "Aorta", "Primary systemic artery distributing oxygenated blood from the left ventricle."),
            ("FMA4720", "Superior Vena Cava", "Large vein returning deoxygenated blood from the upper body to the right atrium."),
            ("FMA10951", "Inferior Vena Cava", "Large vein returning deoxygenated blood from the lower body to the right atrium."),
            ("FMA50872", "Right Pulmonary Artery", "Carries deoxygenated blood from the pulmonary trunk to the right lung."),
            ("FMA50873", "Left Pulmonary Artery", "Carries deoxygenated blood from the pulmonary trunk to the left lung."),
            ("FMA14752", "Right Renal Artery", "Supplies oxygenated arterial blood from the abdominal aorta to the right kidney."),
            ("FMA14753", "Left Renal Artery", "Supplies oxygenated arterial blood from the abdominal aorta to the left kidney."),
            ("FMA22691", "Right Brachial Artery", "Primary arterial conduit supplying the right upper arm."),
            ("FMA22692", "Left Brachial Artery", "Primary arterial conduit supplying the left upper arm."),
            ("FMA22733", "Right Radial Artery", "Forearm artery commonly palpated at the right wrist for pulse assessment."),
            ("FMA22734", "Left Radial Artery", "Forearm artery commonly palpated at the left wrist for pulse assessment."),
            ("FMA70249", "Right Femoral Artery", "Major arterial vessel supplying oxygenated blood to the right lower limb."),
            ("FMA70250", "Left Femoral Artery", "Major arterial vessel supplying oxygenated blood to the left lower limb."),
        ],
    },
    "respiratory": {
        "color": [86, 178, 206, 235],
        "description": "Airways and lungs responsible for oxygen intake and carbon dioxide exchange.",
        "organs": [
            ("FMA7309", "Right Lung", "Three-lobed pulmonary organ performing gas exchange."),
            ("FMA7310", "Left Lung", "Two-lobed pulmonary organ accommodating the cardiac notch."),
            ("FMA7394", "Trachea", "Cartilaginous airway connecting the larynx to the bronchi."),
            ("FMA7395", "Right Main Bronchus", "Primary airway branching from the trachea into the right lung."),
            ("FMA7396", "Left Main Bronchus", "Longer, narrower primary airway branching into the left lung."),
        ],
    },
    "nervous": {
        "color": [232, 188, 92, 255],
        "description": "Central nervous system structures available in BodyParts3D 4.0 (brain, deep structures, brainstem subdivisions, upper cervical spinal cord).",
        "organs": [
            ("FMA50801", "Brain", "Central processing organ for cognition, homeostasis, and sensory-motor integration."),
            ("FMA67944", "Cerebellum", "Posterior cranial structure coordinating balance, posture, and fine motor control."),
            ("FMA79876", "Brainstem", "Relays neural signals between the cerebrum and spinal cord while regulating vital autonomic rhythms."),
            ("FMA67943", "Pons", "Middle brainstem relay coordinating sleep, respiration, and cranial nerve signaling."),
            ("FMA62004", "Medulla Oblongata", "Lower brainstem autonomic center regulating heart rate, breathing, and blood pressure reflexes."),
            ("FMA62008", "Hypothalamus", "Deep diencephalic regulator linking nervous signals to endocrine and temperature homeostasis."),
            ("FMA13889", "Pituitary Gland", "Endocrine master gland positioned below the hypothalamus regulating systemic hormones."),
            ("FMA72713", "Right Hippocampus", "Right medial temporal structure supporting memory consolidation and spatial navigation."),
            ("FMA72714", "Left Hippocampus", "Left medial temporal structure supporting episodic and declarative memory."),
            ("FMA7647", "Spinal Cord (Upper Cervical)", "Upper cervical spinal cord segment present in BodyParts3D 4.0 (thoracic/lumbar segments absent in source archive)."),
        ],
    },
    "digestive": {
        "color": [186, 108, 76, 255],
        "description": "Organs responsible for nutrient digestion, absorption, and metabolic processing.",
        "organs": [
            ("FMA7197", "Liver", "Metabolic hub regulating glycogen storage, bile production, and detoxification."),
            ("FMA7202", "Gallbladder", "Biliary reservoir storing and concentrating bile produced by the liver."),
            ("FMA7148", "Stomach", "Acidic enzymatic chamber initiating protein and food breakdown."),
            ("FMA7131", "Esophagus", "Muscular conduit transporting swallowed food to the stomach."),
            ("FMA7206", "Duodenum", "Initial C-shaped segment of the small intestine receiving chyme, bile, and pancreatic enzymes."),
            ("FMA7198", "Pancreas", "Dual exocrine/endocrine gland secreting digestive enzymes and insulin."),
            ("FMA7200", "Small Intestine", "Primary site for enzymatic digestion and nutrient absorption."),
            ("FMA14541", "Cecum", "Pouch marking the beginning of the large intestine."),
            ("FMA14542", "Appendix", "Small blind-ended pouch attached to the cecum in the lower right abdomen."),
            ("FMA14545", "Ascending Colon", "Initial vertical segment of the large intestine absorbing water and electrolytes."),
            ("FMA14546", "Transverse Colon", "Horizontal segment of the large intestine."),
            ("FMA14547", "Descending Colon", "Left-sided colon segment moving digestive residue distally."),
            ("FMA14544", "Rectum", "Terminal segment of the large intestine."),
        ],
    },
    "urinary": {
        "color": [168, 86, 128, 255],
        "description": "Renal filtration and urinary transport structures maintaining fluid and electrolyte balance.",
        "organs": [
            ("FMA7204", "Right Kidney", "Retroperitoneal organ filtering blood plasma and regulating fluid balance."),
            ("FMA7205", "Left Kidney", "Paired renal filtration organ positioned slightly higher than the right kidney."),
            ("FMA15900", "Urinary Bladder", "Distensible muscular reservoir storing urine."),
            ("FMA15571", "Right Ureter", "Conduit carrying urine from the right kidney to the bladder."),
            ("FMA15572", "Left Ureter", "Conduit carrying urine from the left kidney to the bladder."),
            ("FMA19667", "Urethra", "Distal urinary conduit carrying urine from the bladder (male reference geometry)."),
        ],
    },
    "skeletal": {
        "color": [226, 222, 208, 255],
        "description": "Structural bony framework protecting vital organs and enabling movement.",
        "organs": [
            ("FMA46565", "Skull", "Cranial and facial bones enclosing the brain and sensory organs."),
            ("FMA52748", "Mandible", "Lower jaw bone articulating with the temporal bones for chewing and speech."),
            ("FMA7480", "Rib Cage", "Thoracic cage protecting the heart, lungs, and great vessels."),
            ("FMA7485", "Sternum", "Flat anterior chest bone anchoring the ribs and clavicles."),
            ("FMA13478", "Vertebral Column", "Segmented spine supporting posture and enclosing the spinal cord."),
            ("FMA16202", "Sacrum", "Triangular pelvic bone at the base of the vertebral column."),
            ("FMA9578", "Pelvis", "Pelvic girdle supporting the trunk and transmitting loads to lower limbs."),
            ("FMA13322", "Right Clavicle", "Right collarbone linking the sternum and shoulder."),
            ("FMA13323", "Left Clavicle", "Left collarbone linking the sternum and shoulder."),
            ("FMA13395", "Right Scapula", "Right shoulder blade anchoring upper-limb and thoracic muscles."),
            ("FMA13396", "Left Scapula", "Left shoulder blade anchoring upper-limb and thoracic muscles."),
            ("FMA23130", "Right Humerus", "Long bone of the right upper arm."),
            ("FMA23131", "Left Humerus", "Long bone of the left upper arm."),
            ("FMA23464", "Right Radius", "Lateral forearm bone on the right side."),
            ("FMA23465", "Left Radius", "Lateral forearm bone on the left side."),
            ("FMA23467", "Right Ulna", "Medial forearm bone stabilizing the right elbow joint."),
            ("FMA23468", "Left Ulna", "Medial forearm bone stabilizing the left elbow joint."),
            ("FMA24474", "Right Femur", "Longest load-bearing bone of the right thigh."),
            ("FMA24475", "Left Femur", "Longest load-bearing bone of the left thigh."),
            ("FMA24486", "Right Patella", "Right kneecap sesamoid bone."),
            ("FMA24487", "Left Patella", "Left kneecap sesamoid bone."),
            ("FMA24477", "Right Tibia", "Weight-bearing shinbone of the right lower leg."),
            ("FMA24478", "Left Tibia", "Weight-bearing shinbone of the left lower leg."),
            ("FMA24480", "Right Fibula", "Slender lateral bone of the right lower leg."),
            ("FMA24481", "Left Fibula", "Slender lateral bone of the left lower leg."),
        ],
    },
    "muscular": {
        "color": [178, 72, 72, 255],
        "description": "Available skeletal and respiratory muscles driving breathing, posture, and trunk movement.",
        "organs": [
            ("FMA13295", "Diaphragm", "Primary dome-shaped respiratory muscle separating thorax and abdomen."),
            ("FMA13373", "Right Pectoralis Major", "Major anterior chest muscle driving shoulder adduction and flexion."),
            ("FMA13374", "Left Pectoralis Major", "Major anterior chest muscle on the left thorax."),
            ("FMA13336", "Right External Oblique", "Broad lateral abdominal muscle supporting trunk rotation and core stability."),
            ("FMA13337", "Left External Oblique", "Broad lateral abdominal muscle on the left torso."),
            ("FMA22342", "Right Psoas Major", "Deep hip-flexor and lumbar stabilizing muscle on the right side."),
            ("FMA22343", "Left Psoas Major", "Deep hip-flexor and lumbar stabilizing muscle on the left side."),
        ],
    },
    "reproductive": {
        "color": [132, 114, 178, 255],
        "description": "Pelvic reproductive structures available in the CC BY 4.0 BodyParts3D reference dataset.",
        "organs": [
            ("FMA9600", "Prostate", "Pelvic exocrine gland located inferior to the urinary bladder (male reference dataset)."),
        ],
    },
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def transform_bp3d_to_gltf(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """Transform BodyParts3D (mm, Z-up, -Y forward) -> glTF (m, Y-up, +Z forward)."""
    v = mesh.vertices.copy()
    x = v[:, 0] * 0.001
    y = (v[:, 2] - 920.0) * 0.001
    z = -(v[:, 1] + 130.0) * 0.001
    mesh.vertices = np.column_stack([x, y, z])
    return mesh


def build():
    GLB_OUT.mkdir(parents=True, exist_ok=True)
    WEB_ANATOMY_OUT.mkdir(parents=True, exist_ok=True)

    parts_rows = [l.strip().split("\t") for l in PARTS_TXT.read_text(encoding="utf-8").splitlines() if "\t" in l]
    elem_rows = [l.strip().split("\t") for l in ELEMS_TXT.read_text(encoding="utf-8").splitlines() if "\t" in l]

    z = zipfile.ZipFile(ZIP_PATH, "r")
    zip_files = {n.split("/")[-1].replace(".obj", ""): n for n in z.namelist() if n.endswith(".obj")}

    fma_to_mids: dict[str, list[str]] = {}
    for row in elem_rows:
        if len(row) >= 3 and row[2] in zip_files:
            fma_to_mids.setdefault(row[0], []).append(row[2])
    for row in parts_rows:
        if len(row) >= 2 and row[1] in zip_files:
            fma_to_mids.setdefault(row[0], []).append(row[1])

    source_zip_sha = sha256_file(ZIP_PATH)
    manifest_assets = []

    for sys_id, cfg in SYSTEM_ORGANS.items():
        scene = trimesh.Scene()
        organs_meta = []
        color_rgba = np.array(cfg["color"], dtype=np.uint8)

        for fma_id, organ_name, organ_desc in cfg["organs"]:
            mids = list(dict.fromkeys(fma_to_mids.get(fma_id, [])))
            submeshes = []
            for mid in mids:
                raw_bytes = z.read(zip_files[mid])
                m = trimesh.load(io.BytesIO(raw_bytes), file_type="obj", force="mesh")
                if isinstance(m, trimesh.Trimesh) and len(m.vertices) > 0:
                    submeshes.append(m)
            if not submeshes:
                continue

            combined = trimesh.util.concatenate(submeshes) if len(submeshes) > 1 else submeshes[0]
            combined = transform_bp3d_to_gltf(combined)
            combined.merge_vertices()
            if len(combined.faces) > 18000:
                target_faces = 18000 if sys_id in ("skeletal", "nervous", "digestive") else 22000
                reduction = max(0.1, min(0.88, 1.0 - (target_faces / len(combined.faces))))
                v_simp, f_simp = fast_simplification.simplify(
                    combined.vertices, combined.faces, target_reduction=reduction
                )
                combined = trimesh.Trimesh(vertices=v_simp, faces=f_simp, process=False)
            # Apply clean PBR vertex/material color
            combined.visual = trimesh.visual.ColorVisuals(
                mesh=combined,
                face_colors=np.tile(color_rgba, (len(combined.faces), 1)),
            )
            node_name = f"{fma_id}__{organ_name.replace(' ', '_')}"
            scene.add_geometry(combined, node_name=node_name, geom_name=node_name)

            bounds = combined.bounds.tolist()
            center = combined.centroid.tolist()
            organs_meta.append({
                "fma_id": fma_id,
                "node_name": node_name,
                "name": organ_name,
                "description": organ_desc,
                "mesh_ids": mids[:12],
                "mesh_count": len(mids),
                "vertex_count": int(len(combined.vertices)),
                "face_count": int(len(combined.faces)),
                "center_m": [round(c, 4) for c in center],
                "bounds_m": [[round(v, 4) for v in b] for b in bounds],
            })

        glb_path = GLB_OUT / f"{sys_id}.glb"
        glb_bytes = scene.export(file_type="glb")
        glb_path.write_bytes(glb_bytes)
        shutil.copy2(glb_path, WEB_ANATOMY_OUT / f"{sys_id}.glb")

        glb_sha = sha256_file(glb_path)
        size_kb = round(glb_path.stat().st_size / 1024.0, 1)
        print(f"Built {sys_id}.glb: {len(organs_meta)} organs, {size_kb} KB, sha256={glb_sha[:12]}...")

        manifest_assets.append({
            "asset_id": f"bp3d-{sys_id}-v1",
            "body_system": sys_id,
            "anatomy_structure": f"{sys_id.title()} System ({len(organs_meta)} structures)",
            "description": cfg["description"],
            "source": "Official BodyParts3D (DBCLS)",
            "source_url": "https://dbarchive.biosciencedbc.jp/en/bodyparts3d/download.html",
            "original_filename": "partof_BP3D_4.0_obj_99.zip",
            "original_zip_sha256": source_zip_sha,
            "license": "CC BY 4.0",
            "license_url": "https://creativecommons.org/licenses/by/4.0/",
            "attribution": "BodyParts3D, © The Database Center for Life Science licensed under CC Attribution 4.0 International",
            "redistribution_rights": "Permitted with attribution under CC BY 4.0",
            "commercial_use": "Permitted with attribution under CC BY 4.0",
            "modifications": "Selected system subsets combined from OBJ to glTF 2.0 binary (.glb), converted from mm (Z-up) to meters (Y-up), and assigned system reference colors.",
            "sha256": glb_sha,
            "size_kb": size_kb,
            "local_path": f"assets/anatomy/glb/{sys_id}.glb",
            "web_public_path": f"/anatomy/{sys_id}.glb",
            "organs": organs_meta,
        })

    manifest = {
        "schemaVersion": "1.0.0",
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "modelNotice": "Generic anatomical atlas derived from BodyParts3D (CC BY 4.0). Does not reconstruct patient-specific internal anatomy.",
        "sexModelCoverageNote": "BodyParts3D 4.0 reference dataset is primarily an adult male reference body (female-specific reproductive meshes are not included in this archive and are not fabricated).",
        "assets": manifest_assets,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    shutil.copy2(MANIFEST_PATH, WEB_ANATOMY_OUT / "manifest.json")
    print(f"Wrote manifest with {len(manifest_assets)} system GLBs.")


if __name__ == "__main__":
    build()
