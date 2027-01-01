import React, { Suspense, useEffect, useMemo, useRef, useState, type ComponentRef } from "react";
import { Canvas, type ThreeEvent } from "@react-three/fiber";
import { Environment, Html, OrbitControls, useGLTF } from "@react-three/drei";
import * as THREE from "three";
import { resolveAnatomyAssetUrl } from "../lib/authProvider";

export interface OrganMeta {
  fma_id: string;
  node_name: string;
  name: string;
  description: string;
  center_m: [number, number, number];
}

export interface SystemAsset {
  asset_id: string;
  body_system: string;
  anatomy_structure: string;
  description: string;
  attribution: string;
  web_public_path: string;
  size_kb: number;
  organs: OrganMeta[];
}

interface SystemMeshProps {
  system: SystemAsset;
  selectedNode: string | null;
  showLabels: boolean;
  onSelectOrgan: (system: SystemAsset, organ: OrganMeta) => void;
}

const SystemModel: React.FC<SystemMeshProps> = ({ system, selectedNode, showLabels, onSelectOrgan }) => {
  const { scene } = useGLTF(resolveAnatomyAssetUrl(system.web_public_path));

  const cloned = useMemo(() => {
    const c = scene.clone(true);
    c.traverse((obj) => {
      if ((obj as THREE.Mesh).isMesh) {
        const mesh = obj as THREE.Mesh;
        const isSelected = selectedNode && mesh.name === selectedNode;
        const mat = new THREE.MeshStandardMaterial({
          vertexColors: true,
          roughness: system.body_system === "skeletal" ? 0.55 : 0.42,
          metalness: 0.05,
          transparent: system.body_system === "skeletal" || system.body_system === "respiratory",
          opacity: system.body_system === "skeletal" ? 0.42 : system.body_system === "respiratory" ? 0.85 : 1.0,
          emissive: isSelected ? new THREE.Color("#0070C0") : new THREE.Color("#000000"),
          emissiveIntensity: isSelected ? 0.45 : 0,
        });
        mesh.material = mat;
      }
    });
    return c;
  }, [scene, selectedNode, system.body_system]);

  const handleClick = (e: ThreeEvent<MouseEvent>) => {
    e.stopPropagation();
    const hitName = e.object?.name ?? "";
    const match = system.organs.find((o) => hitName.includes(o.fma_id) || hitName === o.node_name) ?? system.organs[0];
    if (match) onSelectOrgan(system, match);
  };

  return (
    <group onClick={handleClick}>
      <primitive object={cloned} />
      {showLabels &&
        system.organs.slice(0, 3).map((organ) => (
          <Html key={organ.fma_id} position={organ.center_m} center distanceFactor={2.4}>
            <button
              type="button"
              onClick={() => onSelectOrgan(system, organ)}
              className={`px-2 py-0.5 rounded-full text-[10px] font-semibold whitespace-nowrap shadow-sm border transition-transform hover:scale-105 ${
                selectedNode === organ.node_name
                  ? "bg-[#0070C0] text-white border-white"
                  : "bg-white/90 dark:bg-slate-900/90 text-slate-800 dark:text-slate-100 border-slate-300 dark:border-slate-700"
              }`}
            >
              {organ.name}
            </button>
          </Html>
        ))}
    </group>
  );
};

interface ViewerProps {
  systems: SystemAsset[];
  visibleSystems: Record<string, boolean>;
  selectedOrgan: OrganMeta | null;
  showLabels: boolean;
  onSelectOrgan: (system: SystemAsset, organ: OrganMeta) => void;
}

export const AnatomyViewer3D: React.FC<ViewerProps> = ({
  systems,
  visibleSystems,
  selectedOrgan,
  showLabels,
  onSelectOrgan,
}) => {
  const controlsRef = useRef<ComponentRef<typeof OrbitControls>>(null);
  const [webGlSupported, setWebGlSupported] = useState(true);

  useEffect(() => {
    try {
      const canvas = document.createElement("canvas");
      const gl = canvas.getContext("webgl2") || canvas.getContext("webgl");
      if (!gl) setWebGlSupported(false);
    } catch {
      setWebGlSupported(false);
    }
  }, []);

  const activeSystems = systems.filter((s) => visibleSystems[s.body_system]);

  if (!webGlSupported) {
    return (
      <div className="lf-card h-[460px] flex flex-col items-center justify-center p-6 text-center space-y-2">
        <p className="text-sm font-semibold">WebGL unavailable in this browser context</p>
        <p className="text-xs text-[var(--lf-text-muted)]">
          Use the system and organ directory on the right to inspect anatomical metadata and personal overlays.
        </p>
      </div>
    );
  }

  return (
    <div className="lf-card relative h-[480px] md:h-[560px] overflow-hidden bg-gradient-to-b from-slate-50 to-slate-100 dark:from-slate-950 dark:to-slate-900">
      <div className="absolute top-3 left-3 z-10 flex flex-wrap gap-2">
        <span className="px-2.5 py-1 rounded-full text-[11px] font-medium bg-white/85 dark:bg-slate-900/85 border border-[var(--lf-border)]">
          Generic Reference Atlas (BodyParts3D · CC BY 4.0)
        </span>
      </div>

      <div className="absolute top-3 right-3 z-10 flex gap-1.5">
        <button
          type="button"
          onClick={() => controlsRef.current?.reset()}
          className="px-2.5 py-1 rounded-lg text-xs font-medium bg-white/90 dark:bg-slate-900/90 border border-[var(--lf-border)] hover:bg-white"
        >
          Reset View
        </button>
      </div>

      <Canvas camera={{ position: [0, 0.25, 1.55], fov: 42 }} dpr={[1, 2]}>
        <ambientLight intensity={0.75} />
        <directionalLight position={[2.5, 4, 3]} intensity={1.1} />
        <directionalLight position={[-2, -1, -2]} intensity={0.4} />
        <Suspense
          fallback={
            <Html center>
              <div className="px-3 py-1.5 rounded-xl bg-white/90 dark:bg-slate-900/90 text-xs font-medium shadow">
                Loading 3D system meshes…
              </div>
            </Html>
          }
        >
          <group position={[0, -0.1, 0]}>
            {activeSystems.map((sys) => (
              <SystemModel
                key={sys.asset_id}
                system={sys}
                selectedNode={selectedOrgan?.node_name ?? null}
                showLabels={showLabels}
                onSelectOrgan={onSelectOrgan}
              />
            ))}
          </group>
          <Environment preset="studio" />
        </Suspense>
        <OrbitControls ref={controlsRef} enableDamping dampingFactor={0.08} minDistance={0.5} maxDistance={3.5} />
      </Canvas>
    </div>
  );
};
