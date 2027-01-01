import { describe, expect, it } from "vitest";
import { computeBmiLocal, computeMetricSummariesLocal } from "../src/lib/analyticsLocal";

describe("Deterministic local analytics", () => {
  it("computes BMI with explicit clinical limitation notice", () => {
    const res = computeBmiLocal(180, 72);
    expect(res?.bmi).toBe(22.22);
    expect(res?.limitations).toContain("muscle");
  });

  it("refuses to invent trend direction when fewer than 3 readings exist", () => {
    const summaries = computeMetricSummariesLocal([
      {
        id: "1",
        metric_type: "heart_rate_bpm",
        value: 68,
        unit: "bpm",
        recorded_at: "2027-01-01T08:00:00Z",
        source: "Synthetic Watch",
        verification_status: "device_imported",
      },
      {
        id: "2",
        metric_type: "heart_rate_bpm",
        value: 74,
        unit: "bpm",
        recorded_at: "2027-01-02T08:00:00Z",
        source: "Synthetic Watch",
        verification_status: "device_imported",
      },
    ]);
    expect(summaries[0].trend_direction).toBe("insufficient_data");
    expect(summaries[0].data_completeness).toBe("insufficient");
  });
});
