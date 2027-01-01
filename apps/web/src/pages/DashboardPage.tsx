import React, { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Activity, Box, FileText, FlaskConical, Plus } from "lucide-react";
import { useLifeFormStore } from "../store/useLifeFormStore";
import { computeBmiLocal, computeMetricSummariesLocal, type MetricType } from "../lib/analyticsLocal";
import { TrendChart } from "../components/TrendChart";

const METRIC_OPTIONS: { value: MetricType; label: string; unit: string }[] = [
  { value: "weight_kg", label: "Weight", unit: "kg" },
  { value: "systolic_mmhg", label: "Systolic BP", unit: "mmHg" },
  { value: "diastolic_mmhg", label: "Diastolic BP", unit: "mmHg" },
  { value: "heart_rate_bpm", label: "Resting Heart Rate", unit: "bpm" },
  { value: "fasting_glucose_mg_dl", label: "Fasting Glucose", unit: "mg/dL" },
  { value: "daily_steps", label: "Daily Steps", unit: "steps" },
  { value: "sleep_hours", label: "Sleep Duration", unit: "hours" },
];

export const DashboardPage: React.FC = () => {
  const { profile, measurements, documents, addMeasurement } = useLifeFormStore();
  const [metricType, setMetricType] = useState<MetricType>("heart_rate_bpm");
  const [val, setVal] = useState("");
  const [source, setSource] = useState("Manual Log");

  const bmi = useMemo(() => computeBmiLocal(profile.heightCm, profile.weightKg), [profile.heightCm, profile.weightKg]);
  const summaries = useMemo(() => computeMetricSummariesLocal(measurements), [measurements]);

  const handleQuickAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    const num = Number(val);
    if (!Number.isFinite(num) || num <= 0) return;
    const meta = METRIC_OPTIONS.find((m) => m.value === metricType)!;
    await addMeasurement({
      id: `m-${Date.now()}`,
      metric_type: metricType,
      value: num,
      unit: meta.unit,
      recorded_at: new Date().toISOString(),
      source: source.trim() || "Manual Log",
      verification_status: "manual_entry",
    });
    setVal("");
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl md:text-3xl font-bold tracking-tight">Personal Health Overview</h1>
          <p className="text-sm text-[var(--lf-text-muted)]">
            {profile.displayName ? `Welcome, ${profile.displayName}. ` : ""}
            Deterministic personal baselines from your locally encrypted records.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            to="/anatomy"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#0070C0] text-white text-xs font-semibold"
          >
            <Box className="w-3.5 h-3.5" /> Explore 3D Body
          </Link>
          <Link
            to="/records"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-[var(--lf-border)] text-xs font-semibold hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <FileText className="w-3.5 h-3.5" /> Upload Lab Report
          </Link>
          <Link
            to="/simulator"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl border border-[var(--lf-border)] text-xs font-semibold hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <FlaskConical className="w-3.5 h-3.5" /> What If? Lab
          </Link>
        </div>
      </div>

      {/* Top KPI Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="lf-card p-5 space-y-1.5">
          <div className="text-xs font-medium text-[var(--lf-text-muted)]">BMI Context (Weight/Height²)</div>
          {bmi ? (
            <>
              <div className="text-2xl font-bold">{bmi.bmi} kg/m²</div>
              <div className="text-xs text-[#0070C0] dark:text-[#38BDF8] font-medium">{bmi.categoryContext}</div>
              <p className="text-[11px] text-[var(--lf-text-muted)] pt-1">{bmi.limitations}</p>
            </>
          ) : (
            <p className="text-xs text-[var(--lf-text-muted)] pt-1">
              Add height & weight in <Link to="/profile" className="underline text-[#0070C0]">Profile</Link> to compute BMI context.
            </p>
          )}
        </div>

        <div className="lf-card p-5 space-y-1.5">
          <div className="text-xs font-medium text-[var(--lf-text-muted)]">Recorded Measurements</div>
          <div className="text-2xl font-bold">{measurements.length}</div>
          <p className="text-xs text-[var(--lf-text-muted)]">
            {summaries.length} tracked metric type(s) stored encrypted locally.
          </p>
        </div>

        <div className="lf-card p-5 space-y-1.5">
          <div className="text-xs font-medium text-[var(--lf-text-muted)]">Uploaded Documents</div>
          <div className="text-2xl font-bold">{documents.length}</div>
          <p className="text-xs text-[var(--lf-text-muted)]">
            OCR extractions always require your manual review before baseline use.
          </p>
        </div>
      </div>

      {/* Quick Measurement Log */}
      <form onSubmit={handleQuickAdd} className="lf-card p-5 space-y-3">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <Activity className="w-4 h-4 text-[#0070C0]" />
          <span>Log Measurement</span>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
          <select
            value={metricType}
            onChange={(e) => setMetricType(e.target.value as MetricType)}
            className="px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
            aria-label="Measurement metric type"
          >
            {METRIC_OPTIONS.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label} ({m.unit})
              </option>
            ))}
          </select>
          <input
            type="number"
            step="any"
            required
            placeholder="Value"
            value={val}
            onChange={(e) => setVal(e.target.value)}
            className="px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
          />
          <input
            type="text"
            placeholder="Source (e.g., Home Cuff)"
            value={source}
            onChange={(e) => setSource(e.target.value)}
            className="px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
          />
          <button
            type="submit"
            className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl bg-[#0070C0] hover:bg-[#005ea3] text-white text-sm font-semibold"
          >
            <Plus className="w-4 h-4" /> Add Reading
          </button>
        </div>
      </form>

      {/* Personal Baselines & Charts */}
      {summaries.length === 0 ? (
        <div className="lf-card p-8 text-center space-y-2">
          <p className="text-sm font-medium">No personal measurements yet.</p>
          <p className="text-xs text-[var(--lf-text-muted)]">
            Log a measurement above or review an uploaded lab report to build your personal baseline.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {summaries.map((s) => (
            <div key={s.metric_type} className="space-y-3">
              <TrendChart
                title={s.metric_type.replaceAll("_", " ").toUpperCase()}
                unit={s.unit}
                points={measurements.filter((m) => m.metric_type === s.metric_type)}
              />
              <div className="lf-card px-4 py-3 text-xs flex flex-wrap gap-4 justify-between text-[var(--lf-text-muted)]">
                <span>Latest: <strong className="text-[var(--lf-text)]">{s.latest_value} {s.unit}</strong></span>
                <span>Mean: <strong className="text-[var(--lf-text)]">{s.baseline_mean}</strong></span>
                <span>Trend: <strong className="text-[#0070C0]">{s.trend_direction}</strong></span>
                <span>Completeness: <strong>{s.data_completeness}</strong></span>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
