import React, { Component, Suspense, useEffect, useMemo, useRef, useState, type ComponentRef, type ReactNode } from "react";
import { Canvas, useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { Environment, Html, Lightformer, OrbitControls, useGLTF } from "@react-three/drei";
import { RotateCcw, X } from "lucide-react";
import * as THREE from "three";
import {
  ANATOMY_GROUP_OFFSET,
  DEFAULT_CAMERA_POSE,
  REGION_PRESETS,
  disposeMaterialSet,
  findMeshesForOrgan,
  getAncestorNames,
  getSystemColor,
  matchMeshToOrgan,
  type CameraPose,
  type OrganMeta,
  type RegionPresetId,
  type SystemAsset,
} from "../lib/anatomyEngine";
import { resolveAnatomyAssetUrl } from "../lib/authProvider";

interface ErrorBoundaryProps {
  children: ReactNode;
  fallback: ReactNode;
}

class WebGLErrorBoundary extends Component<ErrorBoundaryProps, { hasError: boolean }> {
  state = { hasError: false };

  static getDerivedStateFromError(): { hasError: boolean } {
    return { hasError: true };
  }

  render() {
    if (this.state.hasError) return this.props.fallback;
    return this.props.children;
  }
}

interface SystemMeshProps {
  system: SystemAsset;
  selectedOrgan: OrganMeta | null;
  selectedSystemId: string | null;
  showLabels: boolean;
  layerOpacity: number;
  xRayMode: boolean;
  onSelectOrgan: (system: SystemAsset, organ: OrganMeta) => void;
}

const SystemModel: React.FC<SystemMeshProps> = ({
  system,
  selectedOrgan,
  selectedSystemId,
  showLabels,
  layerOpacity,
  xRayMode,
  onSelectOrgan,
}) => {
  const { scene } = useGLTF(resolveAnatomyAssetUrl(system.web_public_path));
  const groupRef = useRef<THREE.Group>(null);
  const [hoveredName, setHoveredName] = useState<string | null>(null);

  // Clone scene and allocate materials ONCE per loaded system (never re-allocate on organ click)
  const { cloned, materialMap } = useMemo(() => {
    const c = scene.clone(true);
    const map = new Map<THREE.Mesh, THREE.MeshStandardMaterial>();
    const baseHex = getSystemColor(system.body_system);

    c.traverse((obj) => {
      if (!(obj as THREE.Mesh).isMesh) return;
      const mesh = obj as THREE.Mesh;
      if (mesh.geometry && !mesh.geometry.attributes.normal) {
        mesh.geometry.computeVertexNormals();
      }
      const hasVertexColors = Boolean(mesh.geometry?.attributes?.color);
      const isBone = system.body_system === "skeletal";
      const isLung = system.body_system === "respiratory";

      const mat = new THREE.MeshStandardMaterial({
        color: hasVertexColors ? new THREE.Color("#ffffff") : new THREE.Color(baseHex),
        vertexColors: hasVertexColors,
        roughness: isBone ? 0.56 : isLung ? 0.5 : 0.36,
        metalness: isBone ? 0.04 : 0.08,
        transparent: true,
        opacity: isBone ? 0.38 : isLung ? 0.82 : 1.0,
        depthWrite: !isBone,
      });
      mesh.material = mat;
      map.set(mesh, mat);
    });
    return { cloned: c, materialMap: map };
  }, [scene, system.body_system]);

  // Deterministically dispose GPU materials when system unmounts or reloads
  useEffect(() => {
    return () => {
      disposeMaterialSet(materialMap.values());
    };
  }, [materialMap]);

  // Update highlight / opacity / X-ray state in-place on cached materials
  useEffect(() => {
    const isTargetSystem = selectedSystemId === system.body_system;
    const highlightedMeshes =
      isTargetSystem && selectedOrgan ? new Set(findMeshesForOrgan(cloned, selectedOrgan)) : new Set<THREE.Mesh>();
    const hasSelection = Boolean(selectedOrgan);

    const isBone = system.body_system === "skeletal";
    const isLung = system.body_system === "respiratory";
    const systemBaseOpacity = isBone ? (xRayMode ? 0.16 : 0.36) : isLung ? 0.82 : 1.0;

    for (const [mesh, mat] of materialMap.entries()) {
      const isHighlighted = highlightedMeshes.has(mesh);
      const isHovered = hoveredName !== null && mesh.name === hoveredName;

      let targetOpacity = systemBaseOpacity * layerOpacity;
      if (hasSelection && !isHighlighted) {
        if (xRayMode) {
          targetOpacity = Math.min(targetOpacity, isBone ? 0.1 : 0.22);
        } else if (isTargetSystem) {
          targetOpacity = Math.max(0.28, targetOpacity * 0.62);
        }
      }
      if (isHighlighted) {
        targetOpacity = Math.max(0.95, layerOpacity);
      }

      mat.opacity = Math.max(0.05, Math.min(1, targetOpacity));
      mat.transparent = mat.opacity < 0.99;
      mat.depthWrite = mat.opacity >= 0.45;

      if (isHighlighted) {
        mat.emissive.set("#0070C0");
        mat.emissiveIntensity = 0.52;
      } else if (isHovered) {
        mat.emissive.set("#38bdf8");
        mat.emissiveIntensity = 0.24;
      } else {
        mat.emissive.set("#000000");
        mat.emissiveIntensity = 0;
      }
      mat.needsUpdate = true;
    }
  }, [cloned, hoveredName, layerOpacity, materialMap, selectedOrgan, selectedSystemId, system.body_system, xRayMode]);

  useEffect(() => {
    if (typeof document === "undefined") return;
    document.body.style.cursor = hoveredName ? "pointer" : "auto";
    return () => {
      document.body.style.cursor = "auto";
    };
  }, [hoveredName]);

  const handleClick = (e: ThreeEvent<MouseEvent>) => {
    e.stopPropagation();
    const match = matchMeshToOrgan(
      e.object?.name ?? "",
      getAncestorNames(e.object, groupRef.current),
      system.organs
    );
    if (match) onSelectOrgan(system, match);
  };

  const handlePointerOver = (e: ThreeEvent<PointerEvent>) => {
    e.stopPropagation();
    setHoveredName(e.object?.name ?? null);
  };

  const handlePointerOut = (e: ThreeEvent<PointerEvent>) => {
    e.stopPropagation();
    setHoveredName(null);
  };

  // Collision-reduced labels: only show selected organ or up to 3 landmarks in active system
  const visibleLabels = useMemo(() => {
    if (!showLabels) return [];
    if (selectedOrgan && selectedSystemId === system.body_system) {
      return [selectedOrgan];
    }
    if (!selectedSystemId && system.body_system === "cardiovascular") {
      return system.organs.slice(0, 2);
    }
    if (selectedSystemId === system.body_system) {
      return system.organs.slice(0, 3);
    }
    return [];
  }, [selectedOrgan, selectedSystemId, showLabels, system.body_system, system.organs]);

  return (
    <group
      ref={groupRef}
      onClick={handleClick}
      onPointerOver={handlePointerOver}
      onPointerOut={handlePointerOut}
    >
      <primitive object={cloned} />
      {visibleLabels.map((organ) => {
        const isSelected = selectedOrgan?.fma_id === organ.fma_id;
        return (
          <Html key={organ.fma_id} position={organ.center_m} center distanceFactor={2.1}>
            <button
              type="button"
              onClick={(evt) => {
                evt.stopPropagation();
                onSelectOrgan(system, organ);
              }}
              className={`px-2.5 py-1 rounded-full text-[10px] font-semibold whitespace-nowrap shadow-md border backdrop-blur-md transition-transform hover:scale-105 ${
                isSelected
                  ? "bg-[#0070C0] text-white border-white/80"
                  : "bg-white/88 dark:bg-slate-900/88 text-slate-900 dark:text-slate-100 border-slate-200 dark:border-slate-700"
              }`}
            >
              {organ.name}
            </button>
          </Html>
        );
      })}
    </group>
  );
};

interface CameraRigProps {
  pose: CameraPose;
  poseVersion: number;
  controlsRef: React.RefObject<ComponentRef<typeof OrbitControls> | null>;
  animatingRef: React.RefObject<boolean>;
}

const CameraRig: React.FC<CameraRigProps> = ({ pose, poseVersion, controlsRef, animatingRef }) => {
  const { camera } = useThree();
  const goalPos = useMemo(() => new THREE.Vector3(...pose.position), [pose.position]);
  const goalTarget = useMemo(() => new THREE.Vector3(...pose.target), [pose.target]);

  useEffect(() => {
    animatingRef.current = true;
  }, [poseVersion, goalPos, goalTarget, animatingRef]);

  useFrame((_state, delta) => {
    if (!animatingRef.current) return;
    const controls = controlsRef.current;
    if (!controls) return;

    const alpha = 1 - Math.exp(-Math.min(delta, 0.05) * 6.5);
    camera.position.lerp(goalPos, alpha);
    controls.target.lerp(goalTarget, alpha);
    controls.update();

    if (camera.position.distanceTo(goalPos) < 0.002 && controls.target.distanceTo(goalTarget) < 0.002) {
      camera.position.copy(goalPos);
      controls.target.copy(goalTarget);
      controls.update();
      animatingRef.current = false;
    }
  });

  return null;
};

interface ViewerProps {
  systems: SystemAsset[];
  visibleSystems: Record<string, boolean>;
  selectedSystem: SystemAsset | null;
  selectedOrgan: OrganMeta | null;
  showLabels: boolean;
  layerOpacity: number;
  xRayMode: boolean;
  theme: "light" | "dark";
  cameraPose: CameraPose;
  poseVersion: number;
  activeRegion: RegionPresetId | null;
  onSelectRegion: (presetId: RegionPresetId) => void;
  onSelectOrgan: (system: SystemAsset, organ: OrganMeta) => void;
  onClearSelection: () => void;
  onResetView: () => void;
}

export const AnatomyViewer3D: React.FC<ViewerProps> = ({
  systems,
  visibleSystems,
  selectedSystem,
  selectedOrgan,
  showLabels,
  layerOpacity,
  xRayMode,
  theme,
  cameraPose,
  poseVersion,
  activeRegion,
  onSelectRegion,
  onSelectOrgan,
  onClearSelection,
  onResetView,
}) => {
  const controlsRef = useRef<ComponentRef<typeof OrbitControls>>(null);
  const animatingRef = useRef(false);
  const [webGlSupported, setWebGlSupported] = useState(true);
  const [contextLost, setContextLost] = useState(false);
  const [isCompact, setIsCompact] = useState(
    () => (typeof window !== "undefined" ? window.innerWidth < 768 : false)
  );

  useEffect(() => {
    try {
      const canvas = document.createElement("canvas");
      const gl = canvas.getContext("webgl2") || canvas.getContext("webgl");
      if (!gl) setWebGlSupported(false);
    } catch {
      setWebGlSupported(false);
    }

    const onResize = () => setIsCompact(window.innerWidth < 768);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  const activeSystems = systems.filter((s) => visibleSystems[s.body_system]);
  const isDark = theme === "dark";

  const fallbackUi = (
    <div className="lf-card h-[480px] flex flex-col items-center justify-center p-6 text-center space-y-2">
      <p className="text-sm font-semibold">3D WebGL viewport unavailable</p>
      <p className="text-xs text-[var(--lf-text-muted)] max-w-sm">
        {contextLost
          ? "Graphics context was interrupted by the browser. Reload the page to reinitialize rendering."
          : "Use the system toggles and organ directory to inspect anatomical details and personal health overlays."}
      </p>
    </div>
  );

  if (!webGlSupported || contextLost) {
    return fallbackUi;
  }

  return (
    <WebGLErrorBoundary fallback={fallbackUi}>
      <div
        className={`lf-card relative h-[500px] md:h-[580px] overflow-hidden touch-none select-none transition-colors ${
          isDark
            ? "bg-gradient-to-b from-slate-950 via-[#0d1526] to-slate-900"
            : "bg-gradient-to-b from-slate-50 via-white to-slate-100/90"
        }`}
      >
        {/* Top-left subtle reference atlas badge */}
        <div className="absolute top-3 left-3 z-10 flex flex-wrap items-center gap-1.5 pointer-events-none">
          <span className="px-2.5 py-1 rounded-full text-[11px] font-medium bg-white/80 dark:bg-slate-900/80 backdrop-blur-md border border-[var(--lf-border)] text-[var(--lf-text)] shadow-sm">
            Generic Reference Atlas · BodyParts3D (CC BY 4.0)
          </span>
        </div>

        {/* Top-right selection & camera actions */}
        <div className="absolute top-3 right-3 z-10 flex items-center gap-1.5">
          {selectedOrgan && (
            <button
              type="button"
              onClick={onClearSelection}
              aria-label="Clear organ selection"
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl text-[11px] font-semibold bg-white/85 dark:bg-slate-900/85 backdrop-blur-md border border-[var(--lf-border)] hover:bg-white dark:hover:bg-slate-800 transition-colors shadow-sm"
            >
              <X className="w-3.5 h-3.5" /> Clear
            </button>
          )}
          <button
            type="button"
            onClick={onResetView}
            aria-label="Reset camera view"
            className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl text-[11px] font-semibold bg-white/85 dark:bg-slate-900/85 backdrop-blur-md border border-[var(--lf-border)] hover:bg-white dark:hover:bg-slate-800 transition-colors shadow-sm"
          >
            <RotateCcw className="w-3.5 h-3.5" /> Reset View
          </button>
        </div>

        <Canvas
          camera={{ position: DEFAULT_CAMERA_POSE.position, fov: 42, near: 0.04, far: 20 }}
          dpr={isCompact ? [1, 1.5] : [1, 2]}
          gl={{ antialias: true, powerPreference: "high-performance" }}
          onCreated={({ gl }) => {
            const el = gl.domElement;
            el.addEventListener("webglcontextlost", (evt) => {
              evt.preventDefault();
              setContextLost(true);
            });
          }}
        >
          {/* Local procedural studio lighting — zero external HDR network fetches */}
          <ambientLight intensity={isDark ? 0.45 : 0.68} />
          <directionalLight position={[2.2, 3.6, 2.8]} intensity={isDark ? 1.15 : 1.05} />
          <directionalLight position={[-2.4, 0.8, -2.0]} intensity={isDark ? 0.55 : 0.38} color="#bfdbfe" />
          <Environment resolution={256} frames={1}>
            <Lightformer form="rect" intensity={2.2} position={[0, 4, 2]} scale={[6, 3, 1]} color="#f8fafc" />
            <Lightformer form="circle" intensity={1.4} position={[-3, 1.5, 1.5]} scale={3} color="#dbeafe" />
            <Lightformer form="rect" intensity={1.0} position={[3, 0.5, -1.5]} scale={[4, 4, 1]} color="#e0f2fe" />
            <Lightformer form="ring" intensity={0.6} position={[0, -3, 0]} rotation={[-Math.PI / 2, 0, 0]} scale={6} color={isDark ? "#1e293b" : "#cbd5e1"} />
          </Environment>

          <Suspense
            fallback={
              <Html center>
                <div className="px-3.5 py-2 rounded-2xl bg-white/92 dark:bg-slate-900/92 backdrop-blur-md border border-[var(--lf-border)] text-xs font-medium shadow-lg">
                  Loading 3D system meshes…
                </div>
              </Html>
            }
          >
            <group position={ANATOMY_GROUP_OFFSET}>
              {activeSystems.map((sys) => (
                <SystemModel
                  key={sys.asset_id}
                  system={sys}
                  selectedOrgan={selectedOrgan}
                  selectedSystemId={selectedSystem?.body_system ?? null}
                  showLabels={showLabels}
                  layerOpacity={layerOpacity}
                  xRayMode={xRayMode}
                  onSelectOrgan={onSelectOrgan}
                />
              ))}
            </group>
          </Suspense>

          <CameraRig
            pose={cameraPose}
            poseVersion={poseVersion}
            controlsRef={controlsRef}
            animatingRef={animatingRef}
          />
          <OrbitControls
            ref={controlsRef}
            enableDamping
            dampingFactor={0.07}
            enablePan
            screenSpacePanning
            minDistance={0.3}
            maxDistance={3.4}
            minPolarAngle={0.18}
            maxPolarAngle={Math.PI - 0.14}
            target={DEFAULT_CAMERA_POSE.target}
            onStart={() => {
              animatingRef.current = false;
            }}
          />
        </Canvas>

        {/* Bottom-center compact anatomical region preset bar */}
        <div className="absolute bottom-3 left-1/2 -translate-x-1/2 z-10 max-w-[calc(100%-24px)]">
          <div
            role="group"
            aria-label="Anatomical region presets"
            className="flex items-center gap-1 p-1 rounded-2xl bg-white/84 dark:bg-slate-900/84 backdrop-blur-xl border border-[var(--lf-border)] shadow-md overflow-x-auto"
          >
            {REGION_PRESETS.map((preset) => {
              const active = activeRegion === preset.id;
              return (
                <button
                  key={preset.id}
                  type="button"
                  onClick={() => onSelectRegion(preset.id)}
                  title={preset.description}
                  className={`px-2.5 py-1.5 rounded-xl text-[11px] font-semibold whitespace-nowrap transition-all ${
                    active
                      ? "bg-[#0070C0] text-white shadow-sm"
                      : "text-[var(--lf-text-muted)] hover:bg-slate-100 dark:hover:bg-slate-800 hover:text-[var(--lf-text)]"
                  }`}
                >
                  {isCompact ? preset.shortLabel : preset.label}
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </WebGLErrorBoundary>
  );
};
