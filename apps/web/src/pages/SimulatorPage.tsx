import React, { useState } from "react";
import { Info, ShieldAlert } from "lucide-react";
import { runWhatIfApi, type WhatIfResult } from "../lib/apiClient";
import { useLifeFormStore } from "../store/useLifeFormStore";

type ScenarioType = "sugar_intake" | "daily_walking" | "sleep_duration" | "calorie_balance";

export const SimulatorPage: React.FC = () => {
  const { session, profile, measurements } = useLifeFormStore();
  const [scenario, setScenario] = useState<ScenarioType>("sugar_intake");
  const [mode, setMode] = useState<"evidence_based" | "exploratory">("evidence_based");
  const [durationDays, setDurationDays] = useState(30);
  const [sugarG, setSugarG] = useState(60);
  const [baseSteps, setBaseSteps] = useState(4000);
  const [targetSteps, setTargetSteps] = useState(8000);
  const [baseSleep, setBaseSleep] = useState(6.5);
  const [targetSleep, setTargetSleep] = useState(7.5);
  const [calDelta, setCalDelta] = useState(-300);
  const [result, setResult] = useState<WhatIfResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runSimulation = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    const payload: Record<string, unknown> = {
      scenario_type: scenario,
      mode,
      duration_days: durationDays,
      current_weight_kg: profile.weightKg,
      historical_points: measurements.slice(-5).map((m) => ({
        metric_type: m.metric_type,
        value: m.value,
        unit: m.unit,
        recorded_at: m.recorded_at,
        source: m.source,
        verification_status: m.verification_status,
      })),
    };
    if (scenario === "sugar_intake") payload.daily_added_sugar_g = sugarG;
    if (scenario === "daily_walking") {
      payload.baseline_steps_per_day = baseSteps;
      payload.target_steps_per_day = targetSteps;
    }
    if (scenario === "sleep_duration") {
      payload.baseline_sleep_hours = baseSleep;
      payload.target_sleep_hours = targetSleep;
    }
    if (scenario === "calorie_balance") payload.daily_calorie_delta_kcal = calDelta;

    try {
      const res = await runWhatIfApi(payload, session?.access_token);
      setResult(res);
    } catch {
      // Offline deterministic fallback for sugar_intake / walking / sleep / calorie_balance
      const calc: Record<string, number | string> = {};
      if (scenario === "sugar_intake") {
        calc.daily_free_sugar_g = sugarG;
        calc.cumulative_sugar_g = sugarG * durationDays;
        calc.cumulative_sugar_kcal = sugarG * durationDays * 4;
        calc.excess_above_25g_day_total_g = Math.max(0, sugarG - 25) * durationDays;
      } else if (scenario === "daily_walking") {
        calc.daily_step_delta = targetSteps - baseSteps;
        calc.cumulative_extra_steps = (targetSteps - baseSteps) * durationDays;
        calc.estimated_weekly_walking_minutes = Math.round((targetSteps / 100) * 7);
      } else if (scenario === "sleep_duration") {
        calc.daily_sleep_delta_hours = Number((targetSleep - baseSleep).toFixed(2));
        calc.cumulative_sleep_delta_hours = Number(((targetSleep - baseSleep) * durationDays).toFixed(2));
      } else {
        calc.daily_energy_delta_kcal = calDelta;
        calc.cumulative_energy_delta_kcal = calDelta * durationDays;
      }
      setResult({
        scenario_type: scenario,
        mode,
        duration_days: durationDays,
        calculated_metrics: calc,
        guideline_comparisons: [
          "Computed using deterministic local arithmetic while backend API is offline.",
        ],
        scientific_context: [
          "Educational exploration anchored to WHO reference guidelines.",
        ],
        historical_context: `${measurements.length} local measurement(s) available for context.`,
        assumptions: [
          mode === "evidence_based"
            ? "Evidence-based mode reports direct arithmetic and reference thresholds only."
            : "Exploratory mode illustrates hypothetical totals with explicit uncertainty.",
        ],
        cannot_predict: [
          "Cannot predict disease onset, organ damage, or guaranteed medical outcomes after N days.",
        ],
        references: [
          { title: "WHO Sugars Guideline", url: "https://www.who.int/publications/i/item/9789241549028" },
          { title: "WHO Physical Activity", url: "https://www.who.int/news-room/fact-sheets/detail/physical-activity" },
        ],
        disclaimer: "Educational lifestyle exploration only. Not a medical diagnosis or outcome prediction.",
      });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl md:text-3xl font-bold tracking-tight">What If? Lifestyle Simulator</h1>
        <p className="text-sm text-[var(--lf-text-muted)]">
          Deterministic lifestyle calculations separated strictly from exploratory assumptions and AI text.
        </p>
      </div>

      <form onSubmit={runSimulation} className="lf-card p-6 space-y-5">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div>
            <label className="block text-xs font-semibold mb-1.5">Scenario</label>
            <select
              value={scenario}
              onChange={(e) => setScenario(e.target.value as ScenarioType)}
              className="w-full px-3 py-2.5 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
            >
              <option value="sugar_intake">Added / Free Sugar Intake</option>
              <option value="daily_walking">Daily Walking Steps</option>
              <option value="sleep_duration">Sleep Duration Change</option>
              <option value="calorie_balance">Daily Energy Balance</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold mb-1.5">Simulation Mode</label>
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => setMode("evidence_based")}
                className={`py-2 px-3 rounded-xl text-xs font-semibold border ${
                  mode === "evidence_based"
                    ? "bg-[#0070C0] text-white border-[#0070C0]"
                    : "border-[var(--lf-border)] text-[var(--lf-text-muted)]"
                }`}
              >
                Evidence-Based
              </button>
              <button
                type="button"
                onClick={() => setMode("exploratory")}
                className={`py-2 px-3 rounded-xl text-xs font-semibold border ${
                  mode === "exploratory"
                    ? "bg-amber-600 text-white border-amber-600"
                    : "border-[var(--lf-border)] text-[var(--lf-text-muted)]"
                }`}
              >
                Exploratory
              </button>
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold mb-1.5">Duration (Days)</label>
            <input
              type="number"
              min={1}
              max={365}
              value={durationDays}
              onChange={(e) => setDurationDays(Number(e.target.value))}
              className="w-full px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
            />
          </div>
        </div>

        {/* Scenario Parameters */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2">
          {scenario === "sugar_intake" && (
            <div>
              <label className="block text-xs font-semibold mb-1.5">Daily Free Sugar (grams/day)</label>
              <input
                type="number"
                min={0}
                max={500}
                value={sugarG}
                onChange={(e) => setSugarG(Number(e.target.value))}
                className="w-full px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
              />
            </div>
          )}
          {scenario === "daily_walking" && (
            <>
              <div>
                <label className="block text-xs font-semibold mb-1.5">Current Steps / Day</label>
                <input
                  type="number"
                  value={baseSteps}
                  onChange={(e) => setBaseSteps(Number(e.target.value))}
                  className="w-full px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold mb-1.5">Target Steps / Day</label>
                <input
                  type="number"
                  value={targetSteps}
                  onChange={(e) => setTargetSteps(Number(e.target.value))}
                  className="w-full px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
                />
              </div>
            </>
          )}
          {scenario === "sleep_duration" && (
            <>
              <div>
                <label className="block text-xs font-semibold mb-1.5">Current Sleep (hrs/night)</label>
                <input
                  type="number"
                  step="0.5"
                  value={baseSleep}
                  onChange={(e) => setBaseSleep(Number(e.target.value))}
                  className="w-full px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold mb-1.5">Target Sleep (hrs/night)</label>
                <input
                  type="number"
                  step="0.5"
                  value={targetSleep}
                  onChange={(e) => setTargetSleep(Number(e.target.value))}
                  className="w-full px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
                />
              </div>
            </>
          )}
          {scenario === "calorie_balance" && (
            <div>
              <label className="block text-xs font-semibold mb-1.5">Daily Calorie Delta (kcal/day)</label>
              <input
                type="number"
                min={-2000}
                max={2000}
                value={calDelta}
                onChange={(e) => setCalDelta(Number(e.target.value))}
                className="w-full px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
              />
            </div>
          )}
        </div>

        <button
          type="submit"
          disabled={loading}
          className="px-5 py-2.5 rounded-xl bg-[#0070C0] hover:bg-[#005ea3] text-white text-sm font-semibold"
        >
          {loading ? "Computing…" : "Run Deterministic Simulation"}
        </button>

        {error && <p className="text-xs text-rose-600">{error}</p>}
      </form>

      {result && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {Object.entries(result.calculated_metrics).map(([k, v]) => (
              <div key={k} className="lf-card p-4">
                <div className="text-[11px] uppercase tracking-wide text-[var(--lf-text-muted)]">
                  {k.replaceAll("_", " ")}
                </div>
                <div className="text-xl font-bold mt-1">{String(v)}</div>
              </div>
            ))}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="lf-card p-5 space-y-2">
              <h3 className="text-sm font-semibold flex items-center gap-1.5 text-[#0070C0]">
                <Info className="w-4 h-4" /> Guideline & Scientific Context
              </h3>
              <ul className="text-xs space-y-1.5 text-[var(--lf-text-muted)] list-disc pl-4">
                {result.guideline_comparisons.map((g, i) => <li key={i}>{g}</li>)}
                {result.scientific_context.map((s, i) => <li key={`s-${i}`}>{s}</li>)}
              </ul>
              <p className="text-xs pt-2 text-[var(--lf-text)]">{result.historical_context}</p>
            </div>

            <div className="lf-card p-5 space-y-2 border-amber-200 dark:border-amber-900">
              <h3 className="text-sm font-semibold flex items-center gap-1.5 text-amber-700 dark:text-amber-300">
                <ShieldAlert className="w-4 h-4" /> Explicit Assumptions & Limits
              </h3>
              <ul className="text-xs space-y-1.5 text-[var(--lf-text-muted)] list-disc pl-4">
                {result.assumptions.map((a, i) => <li key={i}>{a}</li>)}
                {result.cannot_predict.map((c, i) => <li key={`c-${i}`} className="font-medium text-[var(--lf-text)]">{c}</li>)}
              </ul>
              <p className="text-[11px] pt-2 text-[var(--lf-text-muted)]">{result.disclaimer}</p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
