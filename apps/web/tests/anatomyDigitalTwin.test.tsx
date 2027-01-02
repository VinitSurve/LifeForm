import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import * as THREE from "three";
import manifestJson from "../../../assets/anatomy/manifest.json";
import {
  ANATOMY_GROUP_OFFSET,
  REGION_PRESETS,
  computeCameraPoseForOrgan,
  disposeClonedScene,
  disposeMaterialSet,
  findMeshesForOrgan,
  getSystemCoverageInfo,
  matchMeshToOrgan,
  type AnatomyManifest,
  type OrganMeta,
  type SystemAsset,
} from "../src/lib/anatomyEngine";
import { getMetricsForOrgan } from "../src/lib/anatomyMetricMap";
import type { MeasurementPoint } from "../src/lib/analyticsLocal";
import { OrganInspectorPanel } from "../src/components/OrganInspectorPanel";

const HEART: OrganMeta = {
  fma_id: "FMA7088",
  node_name: "FMA7088__Heart",
  name: "Heart",
  description: "Pumps oxygenated blood via systemic circulation.",
  mesh_ids: ["FJ2417", "FJ2418"],
  mesh_count: 83,
  face_count: 21998,
  center_m: [0.0132, 0.3078, -0.0094],
  bounds_m: [
    [-0.0363, 0.2549, -0.0595],
    [0.0793, 0.3595, 0.0465],
  ],
};

const AORTA: OrganMeta = {
  fma_id: "FMA3734",
  node_name: "FMA3734__Aorta",
  name: "Aorta",
  description: "Primary systemic artery.",
  mesh_ids: ["FJ1931"],
  center_m: [0.0129, 0.2461, -0.035],
  bounds_m: [
    [-0.0068, 0.0268, -0.0849],
    [0.0348, 0.3971, 0.0074],
  ],
};

const CARDIO_SYSTEM: SystemAsset = {
  asset_id: "bp3d-cardiovascular-v1",
  body_system: "cardiovascular",
  anatomy_structure: "Cardiovascular System",
  description: "Heart and great vessels.",
  attribution: "BodyParts3D, DBCLS (CC BY 4.0)",
  web_public_path: "/anatomy/cardiovascular.glb",
  size_kb: 1463.4,
  organs: [HEART, AORTA],
};

describe("3D anatomy engine: organ matching, camera framing & GPU disposal", () => {
  it("matches exact node names, multi-primitive suffixes, mesh_ids, and boundary-safe fma_id", () => {
    expect(matchMeshToOrgan("FMA7088__Heart", [], [HEART, AORTA])?.fma_id).toBe("FMA7088");
    expect(matchMeshToOrgan("FMA7088__Heart_2", [], [HEART, AORTA])?.fma_id).toBe("FMA7088");
    expect(matchMeshToOrgan("FJ2418", [], [HEART, AORTA])?.fma_id).toBe("FMA7088");
    expect(matchMeshToOrgan("part_FJ2417_lod0", [], [HEART, AORTA])?.fma_id).toBe("FMA7088");
    // Boundary safety: FJ24170 must NOT falsely match FJ2417, FMA70880 must NOT match FMA7088
    expect(matchMeshToOrgan("FJ24170", [], [HEART, AORTA])).toBeNull();
    expect(matchMeshToOrgan("FMA70880__Other", [], [HEART, AORTA])).toBeNull();
  });

  it("finds every sub-mesh belonging to a multi-mesh organ subtree", () => {
    const root = new THREE.Group();
    const heartGroup = new THREE.Group();
    heartGroup.name = "FMA7088__Heart";
    const m1 = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial());
    m1.name = "FMA7088__Heart_0";
    const m2 = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial());
    m2.name = "FJ2418";
    heartGroup.add(m1, m2);
    const other = new THREE.Mesh(new THREE.BoxGeometry(), new THREE.MeshStandardMaterial());
    other.name = "FMA3734__Aorta";
    root.add(heartGroup, other);

    const hits = findMeshesForOrgan(root, HEART);
    expect(hits).toHaveLength(2);
    expect(hits).toContain(m1);
    expect(hits).toContain(m2);
    expect(hits).not.toContain(other);
  });

  it("disposes every allocated material exactly once without double-dispose", () => {
    const matA = new THREE.MeshStandardMaterial();
    const matB = new THREE.MeshStandardMaterial();
    const spyA = vi.spyOn(matA, "dispose");
    const spyB = vi.spyOn(matB, "dispose");

    const root = new THREE.Group();
    root.add(new THREE.Mesh(new THREE.BoxGeometry(), matA));
    root.add(new THREE.Mesh(new THREE.BoxGeometry(), matA));
    root.add(new THREE.Mesh(new THREE.BoxGeometry(), matB));

    disposeClonedScene(root);
    expect(spyA).toHaveBeenCalledTimes(1);
    expect(spyB).toHaveBeenCalledTimes(1);

    disposeMaterialSet([matA]);
    expect(spyA).toHaveBeenCalledTimes(2);
  });

  it("computes smooth bounded camera poses aligned with ANATOMY_GROUP_OFFSET", () => {
    const heartPose = computeCameraPoseForOrgan(HEART, 42);
    expect(heartPose.target[0]).toBeCloseTo(HEART.center_m[0] + ANATOMY_GROUP_OFFSET[0], 4);
    expect(heartPose.target[1]).toBeCloseTo(HEART.center_m[1] + ANATOMY_GROUP_OFFSET[1], 4);
    expect(heartPose.target[2]).toBeCloseTo(HEART.center_m[2] + ANATOMY_GROUP_OFFSET[2], 4);

    const dist = Math.hypot(
      heartPose.position[0] - heartPose.target[0],
      heartPose.position[1] - heartPose.target[1],
      heartPose.position[2] - heartPose.target[2]
    );
    expect(dist).toBeGreaterThanOrEqual(0.32);
    expect(dist).toBeLessThanOrEqual(2.6);

    const skullLarge: OrganMeta = {
      ...HEART,
      fma_id: "FMA46565",
      bounds_m: [
        [-0.3, -0.5, -0.3],
        [0.3, 0.5, 0.3],
      ],
    };
    const bigPose = computeCameraPoseForOrgan(skullLarge, 42);
    const bigDist = Math.hypot(
      bigPose.position[0] - bigPose.target[0],
      bigPose.position[1] - bigPose.target[1],
      bigPose.position[2] - bigPose.target[2]
    );
    expect(bigDist).toBeGreaterThan(dist);
    expect(REGION_PRESETS.map((p) => p.id)).toEqual([
      "full_body",
      "head_brain",
      "thorax",
      "abdomen",
      "pelvis",
    ]);
  });

  it("validates shipped BodyParts3D manifest coverage honestly", () => {
    const manifest = manifestJson as unknown as AnatomyManifest;
    expect(manifest.assets).toHaveLength(8);
    let totalOrgans = 0;
    for (const sys of manifest.assets) {
      totalOrgans += sys.organs.length;
      expect(sys.web_public_path).toMatch(/^\/anatomy\/[a-z]+\.glb$/);
      expect(sys.size_kb).toBeGreaterThan(0);
      for (const organ of sys.organs) {
        expect(organ.center_m).toHaveLength(3);
        expect(organ.bounds_m).toHaveLength(2);
      }
    }
    expect(totalOrgans).toBe(53);

    const repro = manifest.assets.find((a) => a.body_system === "reproductive")!;
    expect(getSystemCoverageInfo(repro).tier).toBe("Minimal");
    const muscular = manifest.assets.find((a) => a.body_system === "muscular")!;
    expect(getSystemCoverageInfo(muscular).tier).toBe("Partial");
    const skeletal = manifest.assets.find((a) => a.body_system === "skeletal")!;
    expect(getSystemCoverageInfo(skeletal).tier).toBe("Full Frame");
  });
});

describe("Anatomy health metric mapping & OrganInspectorPanel UI", () => {
  const sampleMeasurements: MeasurementPoint[] = [
    {
      id: "m1",
      metric_type: "heart_rate_bpm",
      value: 68,
      unit: "bpm",
      recorded_at: "2027-01-01T08:00:00Z",
      source: "manual",
      verification_status: "manual_entry",
    },
    {
      id: "m2",
      metric_type: "heart_rate_bpm",
      value: 70,
      unit: "bpm",
      recorded_at: "2027-01-02T08:00:00Z",
      source: "manual",
      verification_status: "manual_entry",
    },
    {
      id: "m3",
      metric_type: "heart_rate_bpm",
      value: 72,
      unit: "bpm",
      recorded_at: "2027-01-03T08:00:00Z",
      source: "device",
      verification_status: "user_verified",
    },
    {
      id: "m4",
      metric_type: "fasting_glucose_mg_dl",
      value: 92,
      unit: "mg/dL",
      recorded_at: "2027-01-03T08:00:00Z",
      source: "lab_pdf",
      verification_status: "user_verified",
    },
  ];

  it("maps only relevant metrics per organ and computes trends only with >= 3 points", () => {
    const heartCtx = getMetricsForOrgan(CARDIO_SYSTEM, HEART, sampleMeasurements, { heightCm: 175, weightKg: 70 });
    expect(heartCtx.entries.map((e) => e.definition.metric_type)).toEqual(["heart_rate_bpm"]);
    expect(heartCtx.entries[0].summary.trend_direction).toBe("increasing");
    expect(heartCtx.missingDefinitions.map((m) => m.metric_type)).toEqual(["systolic_mmhg", "diastolic_mmhg"]);
    expect(heartCtx.bmiContext).toBeNull();

    const skeletalSys: SystemAsset = { ...CARDIO_SYSTEM, body_system: "skeletal", organs: [] };
    const skelCtx = getMetricsForOrgan(skeletalSys, null, [], { heightCm: 175, weightKg: 70 });
    expect(skelCtx.entries).toHaveLength(0);
    expect(skelCtx.bmiContext?.bmi).toBeCloseTo(22.86, 2);
    expect(skelCtx.bmiContext?.dataOrigin).toBe("profile_baseline");

    const skelLoggedCtx = getMetricsForOrgan(
      skeletalSys,
      null,
      [
        {
          id: "w1",
          metric_type: "weight_kg",
          value: 70,
          unit: "kg",
          recorded_at: "2027-01-03T08:00:00Z",
          source: "manual",
          verification_status: "manual_entry",
        },
        {
          id: "h1",
          metric_type: "height_cm",
          value: 175,
          unit: "cm",
          recorded_at: "2027-01-03T08:00:00Z",
          source: "manual",
          verification_status: "manual_entry",
        },
      ],
      { heightCm: null, weightKg: null }
    );
    expect(skelLoggedCtx.bmiContext?.dataOrigin).toBe("measured_logs");

    const reproSys: SystemAsset = { ...CARDIO_SYSTEM, body_system: "reproductive", organs: [] };
    const reproCtx = getMetricsForOrgan(reproSys, null, sampleMeasurements, { heightCm: 175, weightKg: 70 });
    expect(reproCtx.entries).toHaveLength(0);
    expect(reproCtx.missingDefinitions).toHaveLength(0);
  });

  it("renders separate generic reference and empty personal measurement state cleanly", () => {
    render(
      <MemoryRouter>
        <OrganInspectorPanel
          system={CARDIO_SYSTEM}
          organ={HEART}
          measurements={[]}
          profile={{ heightCm: null, weightKg: null }}
          aiResult={null}
          aiLoading={false}
          onAskAi={vi.fn()}
        />
      </MemoryRouter>
    );
    expect(screen.getByText("Heart")).toBeInTheDocument();
    expect(screen.getByText(/Merged from 83 source sub-meshes/i)).toBeInTheDocument();
    expect(screen.getByText(/Your Personal Measurements/i)).toBeInTheDocument();
    expect(screen.getByText(/Separate Overlay/i)).toBeInTheDocument();
    expect(screen.getByText(/No linked personal readings logged yet/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Upload a lab report or log measurements/i })).toHaveAttribute("href", "/records");
  });

  it("renders real measured value, verification badge, and trend when data exists", () => {
    render(
      <MemoryRouter>
        <OrganInspectorPanel
          system={CARDIO_SYSTEM}
          organ={HEART}
          measurements={sampleMeasurements}
          profile={{ heightCm: 175, weightKg: 70 }}
          aiResult={null}
          aiLoading={false}
          onAskAi={vi.fn()}
        />
      </MemoryRouter>
    );
    expect(screen.getByText("Heart Rate")).toBeInTheDocument();
    expect(screen.getByText("72")).toBeInTheDocument();
    expect(screen.getByText("Verified")).toBeInTheDocument();
    expect(screen.getByText(/increasing \(3 pts\)/i)).toBeInTheDocument();
    expect(screen.getByText(/context only, not an organ scan/i)).toBeInTheDocument();
  });
});
