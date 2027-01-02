import * as THREE from "three";

export interface OrganMeta {
  fma_id: string;
  node_name: string;
  name: string;
  description: string;
  mesh_ids?: string[];
  mesh_count?: number;
  vertex_count?: number;
  face_count?: number;
  center_m: [number, number, number];
  bounds_m?: [[number, number, number], [number, number, number]];
}

export interface SystemAsset {
  asset_id: string;
  body_system: string;
  anatomy_structure: string;
  description: string;
  source?: string;
  source_url?: string;
  license?: string;
  attribution: string;
  web_public_path: string;
  size_kb: number;
  organs: OrganMeta[];
}

export interface AnatomyManifest {
  schemaVersion?: string;
  modelNotice?: string;
  sexModelCoverageNote?: string;
  assets: SystemAsset[];
}

export type RegionPresetId = "full_body" | "head_brain" | "thorax" | "abdomen" | "pelvis";

export interface CameraPose {
  position: [number, number, number];
  target: [number, number, number];
}

export interface RegionPreset {
  id: RegionPresetId;
  label: string;
  shortLabel: string;
  description: string;
  recommendedSystems: string[];
  pose: CameraPose;
}

export interface SystemCoverageInfo {
  tier: "Full Frame" | "Core" | "Partial" | "Minimal";
  summary: string;
  limitationNote?: string;
}

/** Shared world-space offset applied to the mounted 3D anatomy group so camera framing matches rendered meshes. */
export const ANATOMY_GROUP_OFFSET: [number, number, number] = [0, -0.1, 0];

/** Anatomically grounded camera presets derived from BodyParts3D meter-space Y-up bounds (-0.945m .. +0.716m). */
export const REGION_PRESETS: RegionPreset[] = [
  {
    id: "full_body",
    label: "Full Body",
    shortLabel: "Body",
    description: "Complete 1.66 m generic reference silhouette with active system overlays.",
    recommendedSystems: ["cardiovascular", "respiratory", "skeletal"],
    pose: {
      position: [0.22, 0.08, 2.38],
      target: [0, -0.18, 0],
    },
  },
  {
    id: "head_brain",
    label: "Head & Brain",
    shortLabel: "Head",
    description: "Cranial vault, brain, cerebellum, brainstem, and upper cervical cord.",
    recommendedSystems: ["nervous", "skeletal"],
    pose: {
      position: [0.18, 0.56, 0.46],
      target: [0, 0.52, -0.04],
    },
  },
  {
    id: "thorax",
    label: "Thorax",
    shortLabel: "Thorax",
    description: "Heart, aorta, vena cava, lungs, trachea, diaphragm, and rib cage.",
    recommendedSystems: ["cardiovascular", "respiratory", "skeletal"],
    pose: {
      position: [0.24, 0.25, 0.72],
      target: [0, 0.18, -0.02],
    },
  },
  {
    id: "abdomen",
    label: "Abdomen",
    shortLabel: "Abdomen",
    description: "Liver, stomach, pancreas, intestines, kidneys, and ureters.",
    recommendedSystems: ["digestive", "urinary", "skeletal"],
    pose: {
      position: [0.22, 0.04, 0.68],
      target: [0, -0.01, -0.02],
    },
  },
  {
    id: "pelvis",
    label: "Pelvis",
    shortLabel: "Pelvis",
    description: "Pelvic girdle, sacrum, urinary bladder, rectum, and available pelvic structures.",
    recommendedSystems: ["urinary", "skeletal", "reproductive"],
    pose: {
      position: [0.2, -0.14, 0.58],
      target: [0, -0.2, -0.03],
    },
  },
];

export const DEFAULT_CAMERA_POSE: CameraPose = REGION_PRESETS[0].pose;

const SYSTEM_COLORS: Record<string, string> = {
  cardiovascular: "#dc4c4c",
  respiratory: "#e59aa5",
  skeletal: "#dfd8c8",
  digestive: "#c9855a",
  nervous: "#eab654",
  urinary: "#8b6fa8",
  muscular: "#b84a4a",
  reproductive: "#7d9ec0",
};

export function getSystemColor(bodySystem: string): string {
  return SYSTEM_COLORS[bodySystem] ?? "#64748b";
}

function hasExactToken(haystack: string, token: string): boolean {
  if (!haystack || !token) return false;
  const escaped = token.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const re = new RegExp(`(?:^|[^A-Za-z0-9])${escaped}(?:$|[^A-Za-z0-9])`);
  return re.test(haystack);
}

/**
 * Match a Three.js mesh name (plus its ancestor group names) to a manifest OrganMeta record.
 * Priority: exact node_name -> boundary-safe mesh_ids (FJxxxx) -> boundary-safe fma_id (FMAxxxx).
 */
export function matchMeshToOrgan(
  meshName: string,
  ancestorNames: string[],
  organs: OrganMeta[]
): OrganMeta | null {
  const candidates = [meshName, ...ancestorNames].filter(Boolean);
  if (candidates.length === 0 || organs.length === 0) return null;

  // 1. Exact node_name match (also catches GLTF multi-primitive suffixes like FMA7088__Heart_1)
  for (const name of candidates) {
    const exact = organs.find(
      (o) => name === o.node_name || (o.node_name && name.startsWith(`${o.node_name}_`))
    );
    if (exact) return exact;
  }

  // 2. Boundary-safe match against manifest mesh_ids (BodyParts3D FJ* identifiers)
  for (const organ of organs) {
    if (!organ.mesh_ids || organ.mesh_ids.length === 0) continue;
    for (const meshId of organ.mesh_ids) {
      if (candidates.some((name) => name === meshId || hasExactToken(name, meshId))) {
        return organ;
      }
    }
  }

  // 3. Boundary-safe FMA ID match (prevents FMA708 matching FMA7088)
  for (const organ of organs) {
    if (!organ.fma_id) continue;
    if (candidates.some((name) => name === organ.fma_id || hasExactToken(name, organ.fma_id))) {
      return organ;
    }
  }

  return null;
}

export function getAncestorNames(object: THREE.Object3D | null, stopAt?: THREE.Object3D | null): string[] {
  const names: string[] = [];
  let cur = object?.parent ?? null;
  while (cur && cur !== stopAt) {
    if (cur.name) names.push(cur.name);
    cur = cur.parent;
  }
  return names;
}

/** Return every THREE.Mesh inside `root` belonging to `organ` (handles multi-mesh organs cleanly). */
export function findMeshesForOrgan(root: THREE.Object3D, organ: OrganMeta): THREE.Mesh[] {
  const matched: THREE.Mesh[] = [];
  root.traverse((obj) => {
    if (!(obj as THREE.Mesh).isMesh) return;
    const mesh = obj as THREE.Mesh;
    const hit = matchMeshToOrgan(mesh.name, getAncestorNames(mesh, root), [organ]);
    if (hit) matched.push(mesh);
  });
  return matched;
}

/** Compute an anatomically framed smooth camera pose from manifest center_m and bounds_m. */
export function computeCameraPoseForOrgan(
  organ: OrganMeta,
  fovDeg = 42,
  groupOffset: [number, number, number] = ANATOMY_GROUP_OFFSET
): CameraPose {
  const target: [number, number, number] = [
    organ.center_m[0] + groupOffset[0],
    organ.center_m[1] + groupOffset[1],
    organ.center_m[2] + groupOffset[2],
  ];

  let radius = 0.14;
  if (organ.bounds_m && organ.bounds_m.length === 2) {
    const [lo, hi] = organ.bounds_m;
    const dx = hi[0] - lo[0];
    const dy = hi[1] - lo[1];
    const dz = hi[2] - lo[2];
    const diag = Math.sqrt(dx * dx + dy * dy + dz * dz);
    radius = Math.max(0.04, diag * 0.5);
  }

  const halfFovRad = ((Math.max(20, Math.min(80, fovDeg)) / 2) * Math.PI) / 180;
  const rawDistance = (radius / Math.sin(halfFovRad)) * 1.9;
  const distance = Math.max(0.32, Math.min(2.6, rawDistance));

  // Slight three-quarter anterior angle gives clear anatomical depth
  const dir = new THREE.Vector3(0.3, 0.14, 0.94).normalize();
  return {
    target,
    position: [
      Number((target[0] + dir.x * distance).toFixed(4)),
      Number((target[1] + dir.y * distance).toFixed(4)),
      Number((target[2] + dir.z * distance).toFixed(4)),
    ],
  };
}

/** Honest coverage classification derived directly from verified manifest metadata. */
export function getSystemCoverageInfo(system: SystemAsset): SystemCoverageInfo {
  const count = system.organs.length;
  switch (system.body_system) {
    case "skeletal":
      return {
        tier: "Full Frame",
        summary: `${count} structural bones (1.66 m simplified frame).`,
        limitationNote: "Hands and feet are omitted in this BodyParts3D 4.0 subset to keep GLB size compact.",
      };
    case "digestive":
      return {
        tier: "Core",
        summary: `${count} GI, hepatobiliary, and pancreatic organs.`,
        limitationNote: "Sigmoid colon and spleen are absent in this source subset.",
      };
    case "cardiovascular":
      return {
        tier: "Core",
        summary: `${count} central heart, great-vessel, and major limb/renal arteries.`,
        limitationNote: "Capillary beds and minor venous branches are omitted for mobile performance.",
      };
    case "respiratory":
      return {
        tier: "Core",
        summary: `${count} thoracic airway, main bronchi, and lung structures.`,
        limitationNote: "Larynx and pharynx are not present in this BodyParts3D 4.0 subset.",
      };
    case "urinary":
      return {
        tier: "Core",
        summary: `${count} upper and lower urinary tract structures (male reference urethra).`,
      };
    case "nervous":
      return {
        tier: "Partial",
        summary: `${count} cranial CNS, deep-nuclei, and brainstem structures.`,
        limitationNote: "Spinal cord mesh covers upper cervical segment (~3.5 cm) only; peripheral nerves are absent.",
      };
    case "muscular":
      return {
        tier: "Partial",
        summary: `${count} thoracic, abdominal, and deep trunk muscles.`,
        limitationNote: "Major limb muscle groups (biceps, quadriceps, calves, gluteals) are absent in this subset.",
      };
    case "reproductive":
      return {
        tier: "Minimal",
        summary: `${count} structure (${system.organs.map((o) => o.name).join(", ") || "limited"}).`,
        limitationNote: "Non-comprehensive reference: complete male and female reproductive meshes are absent in this archive.",
      };
    default:
      return {
        tier: count >= 5 ? "Core" : "Partial",
        summary: `${count} anatomical structure(s) included.`,
      };
  }
}

export function disposeMaterialSet(materials: Iterable<THREE.Material>): void {
  for (const mat of materials) {
    mat.dispose();
  }
}

export function disposeClonedScene(root: THREE.Object3D): void {
  const seenMaterials = new Set<THREE.Material>();
  root.traverse((obj) => {
    if (!(obj as THREE.Mesh).isMesh) return;
    const mesh = obj as THREE.Mesh;
    const mat = mesh.material;
    if (Array.isArray(mat)) {
      mat.forEach((m) => seenMaterials.add(m));
    } else if (mat) {
      seenMaterials.add(mat);
    }
  });
  disposeMaterialSet(seenMaterials);
}
