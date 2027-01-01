export type VerificationStatus = "unverified_ocr" | "user_verified" | "manual_entry" | "device_imported";
export type MetricType =
  | "height_cm"
  | "weight_kg"
  | "systolic_mmhg"
  | "diastolic_mmhg"
  | "heart_rate_bpm"
  | "fasting_glucose_mg_dl"
  | "hba1c_pct"
  | "total_cholesterol_mg_dl"
  | "daily_steps"
  | "sleep_hours";

export interface MeasurementPoint {
  id: string;
  metric_type: MetricType;
  value: number;
  unit: string;
  recorded_at: string;
  source: string;
  verification_status: VerificationStatus;
  reference_low?: number | null;
  reference_high?: number | null;
}

export interface MetricSummary {
  metric_type: MetricType;
  unit: string;
  count: number;
  latest_value: number;
  latest_recorded_at: string;
  latest_source: string;
  latest_verification_status: VerificationStatus;
  baseline_mean: number;
  baseline_median: number;
  min_value: number;
  max_value: number;
  delta_from_previous: number | null;
  trend_direction: "increasing" | "decreasing" | "stable" | "insufficient_data";
  data_completeness: "insufficient" | "limited" | "adequate";
  context_note: string;
}

export interface BMIResult {
  bmi: number;
  categoryContext: string;
  limitations: string;
}

export function computeBmiLocal(heightCm?: number | null, weightKg?: number | null): BMIResult | null {
  if (!heightCm || !weightKg || heightCm <= 0 || weightKg <= 0) return null;
  const hM = heightCm / 100;
  const bmi = Math.round((weightKg / (hM * hM)) * 100) / 100;
  let categoryContext = "Within standard WHO general adult reference band (18.5–24.9 kg/m²)";
  if (bmi < 18.5) categoryContext = "Below standard reference band (< 18.5 kg/m²)";
  else if (bmi >= 25 && bmi < 30) categoryContext = "Above standard general adult reference band (25.0–29.9 kg/m²)";
  else if (bmi >= 30) categoryContext = "Markedly above standard general adult reference band (≥ 30.0 kg/m²)";
  return {
    bmi,
    categoryContext,
    limitations:
      "BMI is a weight-to-height ratio only; it does not distinguish muscle from fat mass or replace clinical assessment.",
  };
}

export function computeMetricSummariesLocal(points: MeasurementPoint[]): MetricSummary[] {
  const groups = new Map<MetricType, MeasurementPoint[]>();
  for (const pt of points) {
    const list = groups.get(pt.metric_type) ?? [];
    list.push(pt);
    groups.set(pt.metric_type, list);
  }

  const summaries: MetricSummary[] = [];
  for (const [metric_type, rawList] of groups.entries()) {
    const ordered = [...rawList].sort(
      (a, b) => new Date(a.recorded_at).getTime() - new Date(b.recorded_at).getTime()
    );
    const vals = ordered.map((p) => p.value);
    const sortedVals = [...vals].sort((a, b) => a - b);
    const count = ordered.length;
    const mean = vals.reduce((acc, v) => acc + v, 0) / count;
    const mid = Math.floor(count / 2);
    const median = count % 2 === 0 ? (sortedVals[mid - 1] + sortedVals[mid]) / 2 : sortedVals[mid];
    const latest = ordered[count - 1];
    const delta = count >= 2 ? Math.round((vals[count - 1] - vals[count - 2]) * 1000) / 1000 : null;

    let completeness: "insufficient" | "limited" | "adequate" = "insufficient";
    let trend: "increasing" | "decreasing" | "stable" | "insufficient_data" = "insufficient_data";
    let note = `Only ${count} point(s) recorded; at least 3 dated points are required before showing a trend line.`;

    if (count >= 3) {
      completeness = count < 6 ? "limited" : "adequate";
      const diff = vals[count - 1] - vals[0];
      const rel = Math.abs(diff) / Math.max(Math.abs(mean), 1e-6);
      trend = rel < 0.02 ? "stable" : diff > 0 ? "increasing" : "decreasing";
      note = `Calculated across ${count} recorded measurements (${completeness} completeness).`;
    }

    summaries.push({
      metric_type,
      unit: latest.unit,
      count,
      latest_value: Math.round(latest.value * 1000) / 1000,
      latest_recorded_at: latest.recorded_at,
      latest_source: latest.source,
      latest_verification_status: latest.verification_status,
      baseline_mean: Math.round(mean * 1000) / 1000,
      baseline_median: Math.round(median * 1000) / 1000,
      min_value: sortedVals[0],
      max_value: sortedVals[count - 1],
      delta_from_previous: delta,
      trend_direction: trend,
      data_completeness: completeness,
      context_note: note,
    });
  }

  return summaries.sort((a, b) => a.metric_type.localeCompare(b.metric_type));
}
