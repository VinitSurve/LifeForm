"""Deterministic personal baseline and longitudinal trend calculations using NumPy, Pandas & SciPy."""

from collections import defaultdict
import numpy as np
import pandas as pd
from scipy import stats

from app.schemas.domain import BaselineRequest, BaselineResponse, BMIContext, MetricSummary


def compute_bmi_context(height_cm: float | None, weight_kg: float | None) -> BMIContext | None:
    if height_cm is None or weight_kg is None or height_cm <= 0:
        return None
    height_m = height_cm / 100.0
    bmi = round(weight_kg / (height_m * height_m), 2)
    if bmi < 18.5:
        cat = "Below standard reference band (< 18.5 kg/m²)"
    elif bmi < 25.0:
        cat = "Within standard WHO general adult reference band (18.5–24.9 kg/m²)"
    elif bmi < 30.0:
        cat = "Above standard general adult reference band (25.0–29.9 kg/m²)"
    else:
        cat = "Markedly above standard general adult reference band (≥ 30.0 kg/m²)"

    return BMIContext(
        bmi=bmi,
        category_context=cat,
        limitations=(
            "BMI is a simple screening ratio of weight to height squared. It does not distinguish "
            "muscle mass from body fat, reflect fat distribution, or replace clinical assessment."
        ),
    )


def compute_baselines_and_trends(req: BaselineRequest) -> BaselineResponse:
    bmi_ctx = compute_bmi_context(req.height_cm, req.weight_kg)
    grouped: dict[str, list] = defaultdict(list)
    for pt in req.measurements:
        grouped[pt.metric_type].append(pt)

    summaries: list[MetricSummary] = []
    warnings: list[str] = []

    for metric_type, points in sorted(grouped.items()):
        ordered = sorted(points, key=lambda p: p.recorded_at)
        values = np.array([p.value for p in ordered], dtype=float)
        latest = ordered[-1]

        count = len(ordered)
        mean_val = float(np.mean(values))
        median_val = float(np.median(values))
        min_val = float(np.min(values))
        max_val = float(np.max(values))
        delta_prev = round(float(values[-1] - values[-2]), 3) if count >= 2 else None

        if count < 3:
            completeness = "insufficient"
            trend_dir = "insufficient_data"
            slope_per_day = None
            ctx_note = (
                f"Only {count} reading(s) recorded; at least 3 dated points are required before "
                "fitting a directional trend line."
            )
            warnings.append(f"{metric_type}: insufficient data ({count} point(s)) for trend line.")
        else:
            completeness = "limited" if count < 6 else "adequate"
            df = pd.DataFrame(
                {
                    "ts": pd.to_datetime([p.recorded_at for p in ordered], utc=True),
                    "val": values,
                }
            )
            days = (df["ts"] - df["ts"].iloc[0]).dt.total_seconds().to_numpy() / 86400.0
            if np.allclose(days, days[0]):
                trend_dir = "insufficient_data"
                slope_per_day = None
                ctx_note = "All points share the same timestamp; distinct dates are needed for a time trend."
            else:
                res = stats.linregress(days, df["val"].to_numpy())
                slope_per_day = round(float(res.slope), 5)
                span_days = max(float(days[-1] - days[0]), 1.0)
                total_change = res.slope * span_days
                rel_change = abs(total_change) / max(abs(mean_val), 1e-6)
                if rel_change < 0.02:
                    trend_dir = "stable"
                elif res.slope > 0:
                    trend_dir = "increasing"
                else:
                    trend_dir = "decreasing"
                ctx_note = (
                    f"Computed across {count} recorded points over {span_days:.1f} day(s) "
                    f"({completeness} completeness)."
                )

        ref_range = None
        if latest.reference_low is not None and latest.reference_high is not None:
            ref_range = f"{latest.reference_low}–{latest.reference_high} {latest.unit}"

        summaries.append(
            MetricSummary(
                metric_type=metric_type,
                unit=latest.unit,
                count=count,
                latest_value=round(float(latest.value), 3),
                latest_recorded_at=latest.recorded_at,
                latest_source=latest.source,
                latest_verification_status=latest.verification_status,
                baseline_mean=round(mean_val, 3),
                baseline_median=round(median_val, 3),
                min_value=round(min_val, 3),
                max_value=round(max_val, 3),
                delta_from_previous=delta_prev,
                trend_direction=trend_dir,
                trend_slope_per_day=slope_per_day,
                data_completeness=completeness,
                reference_range=ref_range,
                context_note=ctx_note,
            )
        )

    return BaselineResponse(bmi_context=bmi_ctx, summaries=summaries, warnings=warnings)
