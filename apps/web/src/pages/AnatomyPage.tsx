import React, { useEffect, useMemo, useState } from "react";
import { Eye, EyeOff, Search, Sparkles, Tag } from "lucide-react";
import { AnatomyViewer3D, type OrganMeta, type SystemAsset } from "../components/AnatomyViewer3D";
import { useLifeFormStore } from "../store/useLifeFormStore";
import { explainHealthApi, type AIExplainResult } from "../lib/apiClient";
import { resolveAnatomyManifestBaseUrl } from "../lib/authProvider";

export const AnatomyPage: React.FC = () => {
  const { measurements, session } = useLifeFormStore();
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
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedSystem, setSelectedSystem] = useState<SystemAsset | null>(null);
  const [selectedOrgan, setSelectedOrgan] = useState<OrganMeta | null>(null);
  const [aiResult, setAiResult] = useState<AIExplainResult | null>(null);
  const [aiLoading, setAiLoading] = useState(false);

  useEffect(() => {
    fetch(`${resolveAnatomyManifestBaseUrl()}/manifest.json`)
      .then((r) => r.json())
      .then((data) => {
        const assets: SystemAsset[] = data.assets ?? [];
        setSystems(assets);
        const cardio = assets.find((a) => a.body_system === "cardiovascular") ?? assets[0] ?? null;
        if (cardio) {
          setSelectedSystem(cardio);
          setSelectedOrgan(cardio.organs[0] ?? null);
        }
      })
      .catch(() => setSystems([]));
  }, []);

  const filteredOrgans = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const list: { sys: SystemAsset; organ: OrganMeta }[] = [];
    for (const sys of systems) {
      for (const organ of sys.organs) {
        if (!q || organ.name.toLowerCase().includes(q) || sys.body_system.includes(q) || organ.fma_id.toLowerCase().includes(q)) {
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
    setAiResult(null);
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
        safety_notice: "Educational anatomy exploration only; generic reference model does not reconstruct individual internal anatomy.",
      });
    } finally {
      setAiLoading(false);
    }
  };

  const latestBpm = measurements.filter((m) => m.metric_type === "heart_rate_bpm").slice(-1)[0];
  const latestGlucose = measurements.filter((m) => m.metric_type === "fasting_glucose_mg_dl").slice(-1)[0];

  return (
    <div className="space-y-5">
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl md:text-3xl font-bold tracking-tight">Interactive 3D Anatomy Twin</h1>
          <p className="text-sm text-[var(--lf-text-muted)]">
            Progressive system loading from BodyParts3D (CC BY 4.0). Generic anatomical reference with personal data overlays.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowLabels((v) => !v)}
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-[var(--lf-border)] text-xs font-semibold hover:bg-slate-100 dark:hover:bg-slate-800 self-start"
        >
          <Tag className="w-3.5 h-3.5" /> {showLabels ? "Hide 3D Labels" : "Show 3D Labels"}
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* 3D Viewport */}
        <div className="lg:col-span-8 space-y-4">
          <AnatomyViewer3D
            systems={systems}
            visibleSystems={visibleSystems}
            selectedOrgan={selectedOrgan}
            showLabels={showLabels}
            onSelectOrgan={handleSelectOrgan}
          />

          {/* System Layer Toggles */}
          <div className="lf-card p-4">
            <div className="text-xs font-semibold text-[var(--lf-text-muted)] mb-2.5">
              BODY SYSTEMS (LAZY-LOADED GLB LAYERS)
            </div>
            <div className="flex flex-wrap gap-2">
              {systems.map((sys) => {
                const active = Boolean(visibleSystems[sys.body_system]);
                return (
                  <button
                    key={sys.asset_id}
                    type="button"
                    onClick={() => toggleSystem(sys.body_system)}
                    className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-semibold border transition-colors ${
                      active
                        ? "bg-[#0070C0] text-white border-[#0070C0]"
                        : "border-[var(--lf-border)] text-[var(--lf-text-muted)] hover:bg-slate-100 dark:hover:bg-slate-800"
                    }`}
                  >
                    {active ? <Eye className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
                    <span className="capitalize">{sys.body_system}</span>
                    <span className="opacity-75 text-[10px]">({sys.size_kb} KB)</span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Right Inspector: Search + Organ Details + Personal Overlay */}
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

            <div className="max-h-44 overflow-y-auto divide-y divide-[var(--lf-border)]">
              {filteredOrgans.map(({ sys, organ }) => (
                <button
                  key={organ.fma_id}
                  type="button"
                  onClick={() => handleSelectOrgan(sys, organ)}
                  className={`w-full text-left px-2 py-2 text-xs flex items-center justify-between hover:bg-slate-50 dark:hover:bg-slate-800/50 rounded-lg ${
                    selectedOrgan?.fma_id === organ.fma_id ? "font-semibold text-[#0070C0]" : ""
                  }`}
                >
                  <span>{organ.name}</span>
                  <span className="text-[10px] text-[var(--lf-text-muted)] capitalize">{sys.body_system}</span>
                </button>
              ))}
            </div>
          </div>

          {selectedOrgan && selectedSystem && (
            <div className="lf-card p-5 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <span className="text-[11px] font-semibold uppercase tracking-wide text-[#0070C0]">
                    {selectedSystem.body_system} · {selectedOrgan.fma_id}
                  </span>
                  <h2 className="text-lg font-bold">{selectedOrgan.name}</h2>
                </div>
              </div>
              <p className="text-xs text-[var(--lf-text-muted)] leading-relaxed">{selectedOrgan.description}</p>

              {/* Personal Overlay */}
              <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/60 border border-[var(--lf-border)] space-y-1">
                <div className="text-[11px] font-semibold">Personal Data Overlay (Separate from Generic Mesh)</div>
                <div className="text-xs text-[var(--lf-text-muted)]">
                  {latestBpm ? `Latest Heart Rate: ${latestBpm.value} ${latestBpm.unit}` : "Heart Rate: not yet logged"} ·{" "}
                  {latestGlucose ? `Glucose: ${latestGlucose.value} ${latestGlucose.unit}` : "Glucose: not yet logged"}
                </div>
              </div>

              <button
                type="button"
                onClick={askAiAboutOrgan}
                disabled={aiLoading}
                className="w-full inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl bg-[#0070C0] text-white text-xs font-semibold"
              >
                <Sparkles className="w-3.5 h-3.5" />
                {aiLoading ? "Explaining…" : "Explain Function & Lifestyle Context"}
              </button>

              {aiResult && (
                <div className="p-3 rounded-xl bg-blue-50/60 dark:bg-slate-800/80 border border-blue-200 dark:border-slate-700 text-xs space-y-1.5">
                  <p>{aiResult.model_generated_interpretation}</p>
                  <p className="text-[10px] text-[var(--lf-text-muted)]">{aiResult.safety_notice}</p>
                </div>
              )}

              <p className="text-[10px] text-[var(--lf-text-muted)] pt-1 border-t border-[var(--lf-border)]">
                Attribution: {selectedSystem.attribution}
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
