import React from "react";
import { Link } from "react-router-dom";
import { Activity, ArrowDownRight, ArrowUpRight, Minus, Sparkles } from "lucide-react";
import { getSystemCoverageInfo, type OrganMeta, type SystemAsset } from "../lib/anatomyEngine";
import { getMetricsForOrgan } from "../lib/anatomyMetricMap";
import type { MeasurementPoint } from "../lib/analyticsLocal";
import type { AIExplainResult } from "../lib/apiClient";
import type { UserProfile } from "../store/useLifeFormStore";

interface OrganInspectorPanelProps {
  system: SystemAsset;
  organ: OrganMeta;
  measurements: MeasurementPoint[];
  profile: Pick<UserProfile, "heightCm" | "weightKg">;
  aiResult: AIExplainResult | null;
  aiLoading: boolean;
  onAskAi: () => void;
}

const VERIFICATION_BADGE: Record<string, string> = {
  user_verified: "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border-emerald-500/25",
  device_imported: "bg-blue-500/12 text-blue-700 dark:text-blue-300 border-blue-500/25",
  manual_entry: "bg-slate-500/12 text-slate-700 dark:text-slate-300 border-slate-500/25",
  unverified_ocr: "bg-amber-500/12 text-amber-700 dark:text-amber-300 border-amber-500/25",
};

const VERIFICATION_LABEL: Record<string, string> = {
  user_verified: "Verified",
  device_imported: "Device",
  manual_entry: "Manual",
  unverified_ocr: "Unverified OCR",
};

function Sparkline({ values }: { values: number[] }) {
  if (values.length < 2) return null;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = Math.max(max - min, 1e-6);
  const w = 108;
  const h = 26;
  const pts = values
    .map((v, i) => {
      const x = (i / (values.length - 1)) * w;
      const y = h - 3 - ((v - min) / span) * (h - 6);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <svg width={w} height={h} className="overflow-visible shrink-0" aria-hidden="true">
      <polyline fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" points={pts} className="text-[#0070C0] dark:text-sky-400" />
    </svg>
  );
}

export const OrganInspectorPanel: React.FC<OrganInspectorPanelProps> = ({
  system,
  organ,
  measurements,
  profile,
  aiResult,
  aiLoading,
  onAskAi,
}) => {
  const coverage = getSystemCoverageInfo(system);
  const metricCtx = getMetricsForOrgan(system, organ, measurements, profile);

  const tierTone =
    coverage.tier === "Minimal"
      ? "bg-amber-500/12 text-amber-700 dark:text-amber-300 border-amber-500/30"
      : coverage.tier === "Partial"
        ? "bg-sky-500/12 text-sky-700 dark:text-sky-300 border-sky-500/30"
        : "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border-emerald-500/30";

  return (
    <div className="lf-card p-5 space-y-4">
      {/* SECTION 1: GENERIC REFERENCE ATLAS */}
      <div className="space-y-2.5">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-[#0070C0] dark:text-sky-400">
              {system.body_system} · {organ.fma_id}
            </span>
            <h2 className="text-lg font-bold leading-snug text-[var(--lf-text)]">{organ.name}</h2>
          </div>
          <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border shrink-0 ${tierTone}`}>
            {coverage.tier}
          </span>
        </div>

        <p className="text-xs text-[var(--lf-text-muted)] leading-relaxed">{organ.description}</p>

        <div className="flex flex-wrap gap-2 text-[10px] text-[var(--lf-text-muted)]">
          {organ.mesh_count ? (
            <span className="px-2 py-0.5 rounded-lg bg-slate-100 dark:bg-slate-800/80">
              {organ.mesh_count === 1
                ? "1 source mesh"
                : `Merged from ${organ.mesh_count} source sub-meshes`}
            </span>
          ) : null}
          {organ.face_count ? (
            <span className="px-2 py-0.5 rounded-lg bg-slate-100 dark:bg-slate-800/80">
              {organ.face_count.toLocaleString()} faces
            </span>
          ) : null}
        </div>

        {coverage.limitationNote && (
          <p className="text-[11px] text-amber-800 dark:text-amber-300 bg-amber-500/10 border border-amber-500/20 rounded-xl px-2.5 py-2 leading-snug">
            Reference Coverage Note: {coverage.limitationNote}
          </p>
        )}
      </div>

      {/* SECTION 2: PERSONAL MEASURED DATA (SEPARATED FROM GENERIC MESH) */}
      <div className="pt-3 border-t border-[var(--lf-border)] space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold text-[var(--lf-text)]">
            <Activity className="w-3.5 h-3.5 text-[#0070C0] dark:text-sky-400" />
            <span>Your Personal Measurements</span>
          </div>
          <span className="text-[9px] uppercase tracking-wide font-semibold text-[var(--lf-text-muted)]">
            Separate Overlay
          </span>
        </div>

        {metricCtx.entries.length > 0 ? (
          <div className="space-y-2.5">
            {metricCtx.entries.map(({ definition, summary, history }) => {
              const TrendIcon =
                summary.trend_direction === "increasing"
                  ? ArrowUpRight
                  : summary.trend_direction === "decreasing"
                    ? ArrowDownRight
                    : Minus;
              const badgeCls =
                VERIFICATION_BADGE[summary.latest_verification_status] ?? VERIFICATION_BADGE.manual_entry;
              const badgeText = VERIFICATION_LABEL[summary.latest_verification_status] ?? "Recorded";

              return (
                <div
                  key={definition.metric_type}
                  className="p-3 rounded-xl bg-slate-50/90 dark:bg-slate-900/60 border border-[var(--lf-border)] space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold">{definition.label}</span>
                    <span className={`px-1.5 py-0.5 rounded-full text-[9px] font-semibold border ${badgeCls}`}>
                      {badgeText}
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <div className="text-base font-bold tabular-nums">
                        {summary.latest_value} <span className="text-xs font-medium text-[var(--lf-text-muted)]">{summary.unit}</span>
                      </div>
                      <div className="flex items-center gap-1 text-[10px] text-[var(--lf-text-muted)]">
                        <TrendIcon className="w-3 h-3" />
                        <span>
                          {summary.trend_direction === "insufficient_data"
                            ? `${summary.count} point(s) · need ≥3 for trend`
                            : `${summary.trend_direction} (${summary.count} pts)`}
                        </span>
                      </div>
                    </div>
                    <Sparkline values={history.map((h) => h.value)} />
                  </div>
                  <p className="text-[10px] text-[var(--lf-text-muted)] leading-snug">
                    {definition.relationshipKind === "direct_systemic"
                      ? "Systemic measurement · context only, not an organ scan."
                      : "Indirect systemic/lifestyle marker · does not directly measure this organ."}
                  </p>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="p-3 rounded-xl bg-slate-50/70 dark:bg-slate-900/40 border border-dashed border-[var(--lf-border)] text-xs text-[var(--lf-text-muted)] space-y-1.5">
            <p className="font-medium text-[var(--lf-text)]">No linked personal readings logged yet</p>
            <p>{metricCtx.scopeNote}</p>
            {metricCtx.missingDefinitions.length > 0 && (
              <Link
                to="/records"
                className="inline-block text-[11px] font-semibold text-[#0070C0] dark:text-sky-400 hover:underline pt-0.5"
              >
                Upload a lab report or log measurements →
              </Link>
            )}
          </div>
        )}

        {metricCtx.bmiContext && (
          <div className="p-3 rounded-xl bg-slate-50/90 dark:bg-slate-900/60 border border-[var(--lf-border)] space-y-1">
            <div className="flex items-center justify-between gap-2 text-xs font-semibold">
              <span>BMI Context</span>
              <span className="px-1.5 py-0.5 rounded-full text-[9px] font-semibold border bg-sky-500/12 text-sky-700 dark:text-sky-300 border-sky-500/25">
                {metricCtx.bmiContext.dataOrigin === "measured_logs"
                  ? "Calculated · Logs"
                  : "Calculated · Profile Default"}
              </span>
            </div>
            <div className="text-sm font-bold tabular-nums">{metricCtx.bmiContext.bmi} kg/m²</div>
            <p className="text-[11px] text-[var(--lf-text-muted)]">{metricCtx.bmiContext.categoryContext}</p>
            <p className="text-[10px] text-[var(--lf-text-muted)] leading-snug">{metricCtx.bmiContext.limitations}</p>
          </div>
        )}

        {metricCtx.entries.length > 0 && metricCtx.missingDefinitions.length > 0 && (
          <p className="text-[10px] text-[var(--lf-text-muted)]">
            Not yet logged: {metricCtx.missingDefinitions.map((m) => m.label).join(", ")}.
          </p>
        )}
      </div>

      {/* SECTION 3: GROUNDED EDUCATIONAL AI EXPLANATION */}
      <div className="pt-1 space-y-2.5">
        <button
          type="button"
          onClick={onAskAi}
          disabled={aiLoading}
          className="w-full inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-xl bg-[#0070C0] hover:bg-[#005fa3] disabled:opacity-60 text-white text-xs font-semibold transition-colors shadow-sm"
        >
          <Sparkles className="w-3.5 h-3.5" />
          {aiLoading ? "Explaining…" : "Explain Function & Lifestyle Context"}
        </button>

        {aiResult && (
          <div className="p-3 rounded-xl bg-blue-50/70 dark:bg-slate-800/80 border border-blue-200/80 dark:border-slate-700 text-xs space-y-1.5">
            <p className="leading-relaxed">{aiResult.model_generated_interpretation}</p>
            <p className="text-[10px] text-[var(--lf-text-muted)]">{aiResult.safety_notice}</p>
          </div>
        )}

        <p className="text-[10px] text-[var(--lf-text-muted)] pt-2 border-t border-[var(--lf-border)] leading-snug">
          Attribution: {system.attribution}
        </p>
      </div>
    </div>
  );
};
