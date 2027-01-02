import React, { useEffect, useMemo, useState } from "react";
import { Eye, EyeOff, Layers, Search, SlidersHorizontal, Tag, X } from "lucide-react";
import { AnatomyViewer3D } from "../components/AnatomyViewer3D";
import { OrganInspectorPanel } from "../components/OrganInspectorPanel";
import {
  DEFAULT_CAMERA_POSE,
  REGION_PRESETS,
  computeCameraPoseForOrgan,
  getSystemColor,
  getSystemCoverageInfo,
  type CameraPose,
  type OrganMeta,
  type RegionPresetId,
  type SystemAsset,
} from "../lib/anatomyEngine";
import { useLifeFormStore } from "../store/useLifeFormStore";
import { explainHealthApi, type AIExplainResult } from "../lib/apiClient";
import { resolveAnatomyManifestBaseUrl } from "../lib/authProvider";

export const AnatomyPage: React.FC = () => {
  const { measurements, profile, session, theme } = useLifeFormStore();
  const [systems, setSystems] = useState<SystemAsset[]>([]);
  const [visibleSystems, setVisibleSystems] = useState<Record<string, boolean>>({
    cardiovascular: true,
    respiratory: true,
    skeletal: true,
    digestive: false,
    nervous: false,
    urinary: false,
    muscular: false,
    reproductive: false,
  });
  const [showLabels, setShowLabels] = useState(true);
  const [xRayMode, setXRayMode] = useState(false);
  const [layerOpacity, setLayerOpacity] = useState(1.0);
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedSystem, setSelectedSystem] = useState<SystemAsset | null>(null);
  const [selectedOrgan, setSelectedOrgan] = useState<OrganMeta | null>(null);
  const [activeRegion, setActiveRegion] = useState<RegionPresetId | null>("full_body");
  const [cameraPose, setCameraPose] = useState<CameraPose>(DEFAULT_CAMERA_POSE);
  const [poseVersion, setPoseVersion] = useState(0);
  const [mobileInspectorOpen, setMobileInspectorOpen] = useState(false);
  const [manifestError, setManifestError] = useState<string | null>(null);
  const [useSameOriginAssets, setUseSameOriginAssets] = useState(false);
  const [aiResult, setAiResult] = useState<AIExplainResult | null>(null);
  const [aiLoading, setAiLoading] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    const primaryBase = resolveAnatomyManifestBaseUrl();

    const loadManifest = async () => {
      const tryFetch = async (base: string) => {
        const res = await fetch(`${base}/manifest.json`, { signal: controller.signal });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      };

      try {
        const data = await tryFetch(primaryBase);
        return { data, fellBack: false };
      } catch (err) {
        if ((err as Error)?.name === "AbortError") throw err;
        if (primaryBase !== "/anatomy") {
          const data = await tryFetch("/anatomy");
          return { data, fellBack: true };
        }
        throw err;
      }
    };

    loadManifest()
      .then(({ data, fellBack }) => {
        setUseSameOriginAssets(fellBack);
        setManifestError(null);
        const assets: SystemAsset[] = data.assets ?? [];
        setSystems(assets);
        const cardio = assets.find((a) => a.body_system === "cardiovascular") ?? assets[0] ?? null;
        if (cardio) {
          setSelectedSystem(cardio);
          setSelectedOrgan(cardio.organs[0] ?? null);
        }
      })
      .catch((err) => {
        if (err?.name !== "AbortError") {
          setSystems([]);
          setManifestError("Unable to load the 3D anatomy manifest. Check connectivity or refresh.");
        }
      });
    return () => controller.abort();
  }, []);

  const filteredOrgans = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const list: { sys: SystemAsset; organ: OrganMeta }[] = [];
    for (const sys of systems) {
      for (const organ of sys.organs) {
        if (
          !q ||
          organ.name.toLowerCase().includes(q) ||
          sys.body_system.includes(q) ||
          organ.fma_id.toLowerCase().includes(q)
        ) {
          list.push({ sys, organ });
        }
      }
    }
    return list;
  }, [systems, searchQuery]);

  const toggleSystem = (sysId: string) => {
    setVisibleSystems((prev) => ({ ...prev, [sysId]: !prev[sysId] }));
  };

  const handleSelectOrgan = (sys: SystemAsset, organ: OrganMeta) => {
    setVisibleSystems((prev) => ({ ...prev, [sys.body_system]: true }));
    setSelectedSystem(sys);
    setSelectedOrgan(organ);
    setActiveRegion(null);
    setCameraPose(computeCameraPoseForOrgan(organ));
    setPoseVersion((v) => v + 1);
    setAiResult(null);
    if (typeof window !== "undefined" && window.innerWidth < 1024) {
      setMobileInspectorOpen(true);
    }
  };

  const handleSelectRegion = (presetId: RegionPresetId) => {
    const preset = REGION_PRESETS.find((p) => p.id === presetId);
    if (!preset) return;
    setActiveRegion(presetId);
    setCameraPose(preset.pose);
    setPoseVersion((v) => v + 1);
    const focusSet = new Set(preset.recommendedSystems);
    setVisibleSystems({
      cardiovascular: focusSet.has("cardiovascular"),
      respiratory: focusSet.has("respiratory"),
      skeletal: focusSet.has("skeletal"),
      digestive: focusSet.has("digestive"),
      nervous: focusSet.has("nervous"),
      urinary: focusSet.has("urinary"),
      muscular: focusSet.has("muscular"),
      reproductive: focusSet.has("reproductive"),
    });
  };

  const handleClearSelection = () => {
    setSelectedOrgan(null);
    setSelectedSystem(null);
    setAiResult(null);
  };

  const handleResetView = () => {
    setActiveRegion("full_body");
    setCameraPose(DEFAULT_CAMERA_POSE);
    setPoseVersion((v) => v + 1);
  };

  const askAiAboutOrgan = async () => {
    if (!selectedOrgan) return;
    setAiLoading(true);
    try {
      const res = await explainHealthApi(
        {
          question: `What does the ${selectedOrgan.name} do, and how does it relate to general lifestyle habits?`,
          topic: "anatomy_structure",
          structure_name: `${selectedOrgan.name} (${selectedOrgan.fma_id})`,
          context_metrics: measurements.slice(-4).map((m) => ({
            metric_type: m.metric_type,
            value: m.value,
            unit: m.unit,
            recorded_at: m.recorded_at,
            source: m.source,
            verification_status: m.verification_status,
          })),
        },
        session?.access_token
      );
      setAiResult(res);
    } catch {
      setAiResult({
        provider_used: "local_grounded_offline",
        user_provided_facts: measurements.slice(-3).map((m) => `${m.metric_type}: ${m.value} ${m.unit}`),
        extracted_unverified_values: [],
        reference_information: [selectedOrgan.description],
        model_generated_interpretation: `${selectedOrgan.name} (${selectedOrgan.fma_id}): ${selectedOrgan.description} Displayed on a generic CC BY 4.0 anatomical atlas with your personal measurement overlays.`,
        citations: [{ title: "BodyParts3D (DBCLS, CC BY 4.0)", url: "https://dbarchive.biosciencedbc.jp/en/bodyparts3d/" }],
        safety_notice:
          "Educational anatomy exploration only; generic reference model does not reconstruct individual internal anatomy.",
      });
    } finally {
      setAiLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Header & Quick View Controls */}
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl md:text-3xl font-bold tracking-tight">Interactive 3D Anatomy Twin</h1>
          <p className="text-sm text-[var(--lf-text-muted)]">
            Generic CC BY 4.0 BodyParts3D reference atlas with smooth region focus and separate personal overlays.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setXRayMode((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border text-xs font-semibold transition-colors ${
              xRayMode
                ? "bg-[#0070C0] text-white border-[#0070C0]"
                : "border-[var(--lf-border)] hover:bg-slate-100 dark:hover:bg-slate-800"
            }`}
          >
            <Layers className="w-3.5 h-3.5" /> X-Ray
          </button>
          <button
            type="button"
            onClick={() => setShowLabels((v) => !v)}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-[var(--lf-border)] text-xs font-semibold hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
          >
            <Tag className="w-3.5 h-3.5" /> {showLabels ? "Hide Labels" : "Show Labels"}
          </button>
          {selectedOrgan && (
            <button
              type="button"
              onClick={() => setMobileInspectorOpen(true)}
              className="lg:hidden inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-[#0070C0] text-white text-xs font-semibold"
            >
              <SlidersHorizontal className="w-3.5 h-3.5" /> Inspect
            </button>
          )}
        </div>
      </div>

      {manifestError && (
        <div
          role="alert"
          className="px-4 py-3 rounded-2xl border border-amber-500/30 bg-amber-500/10 text-amber-800 dark:text-amber-300 text-xs font-medium"
        >
          {manifestError}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* 3D Viewport + System Controls */}
        <div className="lg:col-span-8 space-y-4">
          <AnatomyViewer3D
            systems={systems}
            visibleSystems={visibleSystems}
            selectedSystem={selectedSystem}
            selectedOrgan={selectedOrgan}
            showLabels={showLabels}
            hideHtmlLabels={mobileInspectorOpen}
            useSameOrigin={useSameOriginAssets}
            layerOpacity={layerOpacity}
            xRayMode={xRayMode}
            theme={theme}
            cameraPose={cameraPose}
            poseVersion={poseVersion}
            activeRegion={activeRegion}
            onSelectRegion={handleSelectRegion}
            onSelectOrgan={handleSelectOrgan}
            onClearSelection={handleClearSelection}
            onResetView={handleResetView}
          />

          {/* System Layer Toggles & Opacity Slider */}
          <div className="lf-card p-4 space-y-3.5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--lf-text-muted)]">
                Body Systems · Lazy-Loaded GLB Layers
              </div>
              <label className="flex items-center gap-2 text-[11px] font-medium text-[var(--lf-text-muted)]">
                <span>Opacity</span>
                <input
                  type="range"
                  min={0.2}
                  max={1}
                  step={0.05}
                  value={layerOpacity}
                  onChange={(e) => setLayerOpacity(Number(e.target.value))}
                  aria-label="Anatomical layer opacity"
                  className="w-24 accent-[#0070C0]"
                />
                <span className="tabular-nums w-8 text-right">{Math.round(layerOpacity * 100)}%</span>
              </label>
            </div>

            <div className="flex flex-wrap gap-2">
              {systems.map((sys) => {
                const active = Boolean(visibleSystems[sys.body_system]);
                const cov = getSystemCoverageInfo(sys);
                return (
                  <button
                    key={sys.asset_id}
                    type="button"
                    onClick={() => toggleSystem(sys.body_system)}
                    title={cov.limitationNote ? `${cov.summary} ${cov.limitationNote}` : cov.summary}
                    className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold border transition-all ${
                      active
                        ? "bg-[#0070C0] text-white border-[#0070C0] shadow-sm"
                        : "border-[var(--lf-border)] text-[var(--lf-text-muted)] hover:bg-slate-100 dark:hover:bg-slate-800"
                    }`}
                  >
                    <span
                      className="w-2 h-2 rounded-full shrink-0 border border-white/40"
                      style={{ backgroundColor: getSystemColor(sys.body_system) }}
                    />
                    {active ? <Eye className="w-3 h-3" /> : <EyeOff className="w-3 h-3" />}
                    <span className="capitalize">{sys.body_system}</span>
                    <span className="opacity-75 text-[10px]">({sys.size_kb} KB)</span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Desktop Right Rail: Directory + Organ Inspector */}
        <div className="lg:col-span-4 space-y-4">
          <div className="lf-card p-4 space-y-3">
            <div className="relative">
              <Search className="w-4 h-4 absolute left-3 top-2.5 text-[var(--lf-text-muted)]" />
              <input
                type="search"
                placeholder="Search organs, FMA ID, or system…"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="w-full pl-9 pr-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
              />
            </div>

            <div className="max-h-48 overflow-y-auto divide-y divide-[var(--lf-border)]">
              {filteredOrgans.map(({ sys, organ }) => {
                const isSelected = selectedOrgan?.fma_id === organ.fma_id;
                return (
                  <button
                    key={organ.fma_id}
                    type="button"
                    onClick={() => handleSelectOrgan(sys, organ)}
                    className={`w-full text-left px-2.5 py-2 text-xs flex items-center justify-between transition-colors rounded-lg ${
                      isSelected
                        ? "bg-[#0070C0]/10 font-semibold text-[#0070C0] dark:text-sky-400"
                        : "hover:bg-slate-50 dark:hover:bg-slate-800/50"
                    }`}
                  >
                    <span className="truncate">{organ.name}</span>
                    <span className="text-[10px] text-[var(--lf-text-muted)] capitalize shrink-0 ml-2">
                      {sys.body_system}
                    </span>
                  </button>
                );
              })}
              {filteredOrgans.length === 0 && (
                <div className="py-4 text-center text-xs text-[var(--lf-text-muted)]">
                  No anatomical structures match “{searchQuery}”.
                </div>
              )}
            </div>
          </div>

          {/* Desktop Inspector */}
          {selectedOrgan && selectedSystem && (
            <div className="hidden lg:block">
              <OrganInspectorPanel
                system={selectedSystem}
                organ={selectedOrgan}
                measurements={measurements}
                profile={profile}
                aiResult={aiResult}
                aiLoading={aiLoading}
                onAskAi={askAiAboutOrgan}
              />
            </div>
          )}
        </div>
      </div>

      {/* Mobile Responsive Slide-Over Drawer for Organ Inspector */}
      {mobileInspectorOpen && selectedOrgan && selectedSystem && (
        <div
          className="lg:hidden fixed inset-0 z-[100] flex items-end bg-slate-950/50 backdrop-blur-xs"
          onClick={() => setMobileInspectorOpen(false)}
        >
          <div
            className="w-full max-h-[82vh] overflow-y-auto rounded-t-3xl bg-[var(--lf-bg)] p-4 pb-6 shadow-2xl border-t border-[var(--lf-border)]"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs font-semibold text-[var(--lf-text-muted)]">Organ Inspector</span>
              <button
                type="button"
                onClick={() => setMobileInspectorOpen(false)}
                aria-label="Close inspector"
                className="p-1.5 rounded-full bg-slate-200/70 dark:bg-slate-800"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <OrganInspectorPanel
              system={selectedSystem}
              organ={selectedOrgan}
              measurements={measurements}
              profile={profile}
              aiResult={aiResult}
              aiLoading={aiLoading}
              onAskAi={askAiAboutOrgan}
            />
          </div>
        </div>
      )}
    </div>
  );
};
