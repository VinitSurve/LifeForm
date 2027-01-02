import {
  computeBmiLocal,
  computeMetricSummariesLocal,
  type BMIResult,
  type MeasurementPoint,
  type MetricSummary,
  type MetricType,
} from "./analyticsLocal";
import type { OrganMeta, SystemAsset } from "./anatomyEngine";
import type { UserProfile } from "../store/useLifeFormStore";

export interface LinkedMetricDefinition {
  metric_type: MetricType;
  label: string;
  clinicalContext: string;
  relationshipKind: "direct_systemic" | "indirect_context";
}

export interface LinkedMetricEntry {
  definition: LinkedMetricDefinition;
  summary: MetricSummary;
  history: { value: number; recorded_at: string }[];
}

export interface BmiOverlayContext extends BMIResult {
  dataOrigin: "measured_logs" | "profile_baseline";
}

export interface OrganMetricContext {
  entries: LinkedMetricEntry[];
  missingDefinitions: LinkedMetricDefinition[];
  bmiContext: BmiOverlayContext | null;
  scopeNote: string;
}

const METRIC_DEFS: Record<MetricType, LinkedMetricDefinition> = {
  heart_rate_bpm: {
    metric_type: "heart_rate_bpm",
    label: "Heart Rate",
    clinicalContext: "Resting/logged pulse rate (bpm) related to systemic cardiac workload.",
    relationshipKind: "direct_systemic",
  },
  systolic_mmhg: {
    metric_type: "systolic_mmhg",
    label: "Systolic Blood Pressure",
    clinicalContext: "Peak arterial pressure during ventricular contraction (mmHg) — systemic measure.",
    relationshipKind: "direct_systemic",
  },
  diastolic_mmhg: {
    metric_type: "diastolic_mmhg",
    label: "Diastolic Blood Pressure",
    clinicalContext: "Baseline arterial pressure between heartbeats (mmHg) — systemic measure.",
    relationshipKind: "direct_systemic",
  },
  total_cholesterol_mg_dl: {
    metric_type: "total_cholesterol_mg_dl",
    label: "Total Cholesterol",
    clinicalContext: "Serum lipid marker — systemic vascular/metabolic context, not an organ scan.",
    relationshipKind: "indirect_context",
  },
  fasting_glucose_mg_dl: {
    metric_type: "fasting_glucose_mg_dl",
    label: "Fasting Blood Glucose",
    clinicalContext: "Baseline blood sugar marker — reflects systemic regulation, not organ imaging.",
    relationshipKind: "indirect_context",
  },
  hba1c_pct: {
    metric_type: "hba1c_pct",
    label: "HbA1c",
    clinicalContext: "Calculated 2–3 month average glycemic estimate (%) from blood lab test.",
    relationshipKind: "indirect_context",
  },
  weight_kg: {
    metric_type: "weight_kg",
    label: "Body Weight",
    clinicalContext: "Longitudinal whole-body mass measurement (kg).",
    relationshipKind: "indirect_context",
  },
  height_cm: {
    metric_type: "height_cm",
    label: "Height",
    clinicalContext: "Standing height used for calculated BMI ratio (cm).",
    relationshipKind: "indirect_context",
  },
  daily_steps: {
    metric_type: "daily_steps",
    label: "Daily Steps",
    clinicalContext: "Lifestyle activity count linked indirectly to musculoskeletal & cardiorespiratory health.",
    relationshipKind: "indirect_context",
  },
  sleep_hours: {
    metric_type: "sleep_hours",
    label: "Sleep Duration",
    clinicalContext: "Lifestyle recovery duration — general autonomic context, not neuroimaging.",
    relationshipKind: "indirect_context",
  },
};

const SYSTEM_METRIC_MAP: Record<string, { metrics: MetricType[]; note: string }> = {
  cardiovascular: {
    metrics: ["heart_rate_bpm", "systolic_mmhg", "diastolic_mmhg", "total_cholesterol_mg_dl"],
    note: "Personal cardiovascular logs are shown separately as overlays and do not modify generic heart/vessel geometry.",
  },
  digestive: {
    metrics: ["fasting_glucose_mg_dl", "hba1c_pct", "total_cholesterol_mg_dl"],
    note: "Metabolic markers provide educational context alongside hepatobiliary and pancreatic anatomy.",
  },
  skeletal: {
    metrics: ["weight_kg", "height_cm", "daily_steps"],
    note: "BMI and activity context are statistical ratios only and do not represent bone density or individual skeletal geometry.",
  },
  muscular: {
    metrics: ["weight_kg", "daily_steps", "sleep_hours"],
    note: "BMI cannot distinguish lean muscle mass from adipose tissue; activity logs reflect recorded movement only.",
  },
  nervous: {
    metrics: ["sleep_hours", "heart_rate_bpm"],
    note: "Logged sleep and resting heart rate offer general autonomic/recovery context only.",
  },
  respiratory: {
    metrics: ["daily_steps", "heart_rate_bpm"],
    note: "SpO₂ and spirometry values are not currently tracked in the local LIFEFORM metric schema.",
  },
  urinary: {
    metrics: ["systolic_mmhg", "diastolic_mmhg"],
    note: "Blood pressure is shown for vascular-renal context; lab markers such as eGFR/creatinine are not yet mapped.",
  },
  reproductive: {
    metrics: [],
    note: "No personal reproductive-system metrics are mapped in the current local health schema.",
  },
};

/** Organ-level refinement so selecting specific organs displays the most relevant metrics first. */
const ORGAN_METRIC_OVERRIDES: Record<string, MetricType[]> = {
  FMA7088: ["heart_rate_bpm", "systolic_mmhg", "diastolic_mmhg"], // Heart
  FMA3734: ["systolic_mmhg", "diastolic_mmhg", "total_cholesterol_mg_dl"], // Aorta
  FMA7198: ["fasting_glucose_mg_dl", "hba1c_pct"], // Pancreas
  FMA7197: ["total_cholesterol_mg_dl", "fasting_glucose_mg_dl"], // Liver
  FMA7202: ["total_cholesterol_mg_dl"], // Gallbladder
  FMA50801: ["sleep_hours"], // Brain
  FMA7204: ["systolic_mmhg", "diastolic_mmhg"], // Right Kidney
  FMA7205: ["systolic_mmhg", "diastolic_mmhg"], // Left Kidney
};

export function getMetricsForOrgan(
  system: SystemAsset,
  organ: OrganMeta | null,
  measurements: MeasurementPoint[],
  profile: Pick<UserProfile, "heightCm" | "weightKg">
): OrganMetricContext {
  const sysConfig = SYSTEM_METRIC_MAP[system.body_system] ?? {
    metrics: [],
    note: "No personal health metrics are mapped to this system.",
  };
  const metricKeys =
    (organ && ORGAN_METRIC_OVERRIDES[organ.fma_id]) || sysConfig.metrics;

  const summaries = computeMetricSummariesLocal(measurements);
  const summaryMap = new Map<MetricType, MetricSummary>();
  for (const s of summaries) summaryMap.set(s.metric_type, s);

  const entries: LinkedMetricEntry[] = [];
  const missingDefinitions: LinkedMetricDefinition[] = [];

  for (const key of metricKeys) {
    const def = METRIC_DEFS[key];
    const summary = summaryMap.get(key);
    if (!summary) {
      missingDefinitions.push(def);
      continue;
    }
    const history = measurements
      .filter((m) => m.metric_type === key)
      .sort((a, b) => new Date(a.recorded_at).getTime() - new Date(b.recorded_at).getTime())
      .slice(-8)
      .map((m) => ({ value: m.value, recorded_at: m.recorded_at }));
    entries.push({ definition: def, summary, history });
  }

  const weightSummary = summaryMap.get("weight_kg");
  const heightSummary = summaryMap.get("height_cm");
  const latestWeight = weightSummary?.latest_value ?? profile.weightKg;
  const latestHeight = heightSummary?.latest_value ?? profile.heightCm;
  const includeBmi = system.body_system === "skeletal" || system.body_system === "muscular";
  const rawBmi = includeBmi ? computeBmiLocal(latestHeight, latestWeight) : null;
  const bmiContext: BmiOverlayContext | null = rawBmi
    ? {
        ...rawBmi,
        dataOrigin: weightSummary && heightSummary ? "measured_logs" : "profile_baseline",
      }
    : null;

  return {
    entries,
    missingDefinitions,
    bmiContext,
    scopeNote: sysConfig.note,
  };
}
