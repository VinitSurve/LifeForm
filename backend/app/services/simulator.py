"""Deterministic Two-Mode 'What If?' lifestyle simulation engine."""

from app.core.errors import LifeFormError
from app.schemas.domain import WhatIfRequest, WhatIfResponse

WHO_SUGAR_REF = {
    "title": "WHO — Guideline: Sugars Intake for Adults and Children",
    "url": "https://www.who.int/publications/i/item/9789241549028",
}
WHO_ACTIVITY_REF = {
    "title": "WHO — Physical Activity Fact Sheet",
    "url": "https://www.who.int/news-room/fact-sheets/detail/physical-activity",
}


def run_what_if_simulation(req: WhatIfRequest) -> WhatIfResponse:
    days = req.duration_days
    hist_summary = (
        f"{len(req.historical_points)} historical measurement point(s) provided for personal context."
        if req.historical_points
        else "No historical personal points supplied; results reflect scenario arithmetic and general guidelines only."
    )

    if req.scenario_type == "sugar_intake":
        if req.daily_added_sugar_g is None:
            raise LifeFormError(400, "VALIDATION_ERROR", "daily_added_sugar_g is required for sugar_intake scenario.")
        daily_g = req.daily_added_sugar_g
        total_g = round(daily_g * days, 2)
        total_kcal = round(total_g * 4.0, 2)  # 4 kcal per gram of carbohydrate/sugar
        who_conditional_g = 25.0  # WHO conditional recommendation (~5% of 2000 kcal)
        who_strong_g = 50.0       # WHO strong recommendation (<10% of 2000 kcal)
        excess_vs_25 = round(max(0.0, daily_g - who_conditional_g) * days, 2)

        calc = {
            "daily_free_sugar_g": daily_g,
            "cumulative_sugar_g": total_g,
            "cumulative_sugar_kcal": total_kcal,
            "excess_above_25g_day_total_g": excess_vs_25,
        }
        comparisons = [
            f"Daily intake ({daily_g:.1f} g/day) vs. WHO strong threshold (< 50 g/day on a 2,000 kcal reference diet).",
            f"Daily intake ({daily_g:.1f} g/day) vs. WHO conditional target (~25 g/day / 6 tsp on a 2,000 kcal reference diet).",
        ]
        science = [
            "Free sugars contribute ~4 kcal per gram without essential micronutrients.",
            "Higher sustained free-sugar intake is associated in population studies with higher dental caries risk and excess energy intake.",
        ]
        assumptions = (
            ["Pure cumulative arithmetic (grams × days × 4 kcal/g) against WHO 2,000 kcal/day reference thresholds."]
            if req.mode == "evidence_based"
            else [
                "Exploratory mode assumes constant daily intake without dietary compensation or day-to-day metabolic adaptation.",
                "Individual glucose response varies substantially with total diet, fiber, activity, sleep, and genetics.",
            ]
        )
        cannot_predict = [
            "Cannot predict whether an individual will develop diabetes, fatty liver, or organ damage in a given number of days.",
            "Cannot predict individual blood glucose spikes or weight change without total diet and energy expenditure.",
        ]
        refs = [WHO_SUGAR_REF]

    elif req.scenario_type == "daily_walking":
        if req.baseline_steps_per_day is None or req.target_steps_per_day is None:
            raise LifeFormError(
                400,
                "VALIDATION_ERROR",
                "baseline_steps_per_day and target_steps_per_day are required for daily_walking scenario.",
            )
        delta_steps = req.target_steps_per_day - req.baseline_steps_per_day
        total_extra_steps = delta_steps * days
        est_minutes_per_day = round(req.target_steps_per_day / 100.0, 1)  # ~100 steps/min moderate cadence
        weekly_minutes = round(est_minutes_per_day * 7.0, 1)
        calc = {
            "daily_step_delta": delta_steps,
            "cumulative_extra_steps": total_extra_steps,
            "estimated_daily_walking_minutes": est_minutes_per_day,
            "estimated_weekly_walking_minutes": weekly_minutes,
        }
        comparisons = [
            f"Estimated {weekly_minutes:.0f} min/week at ~100 steps/min cadence vs. WHO adult guideline of 150–300 min/week moderate aerobic activity."
        ]
        science = [
            "Regular walking contributes toward weekly aerobic activity targets linked to cardiovascular and metabolic health in population guidance."
        ]
        assumptions = (
            ["Cadence conversion uses an approximate 100 steps/minute moderate walking pace."]
            if req.mode == "evidence_based"
            else [
                "Exploratory mode assumes consistent daily adherence and unchanged baseline nutrition/sleep.",
                "Actual physiological adaptation depends on terrain, pace intensity, baseline fitness, and recovery.",
            ]
        )
        cannot_predict = [
            "Cannot guarantee specific blood pressure, resting heart rate, or weight outcomes after N days.",
            "Cannot predict injury risk or individual cardiorespiratory VO2max change.",
        ]
        refs = [WHO_ACTIVITY_REF]

    elif req.scenario_type == "sleep_duration":
        if req.baseline_sleep_hours is None or req.target_sleep_hours is None:
            raise LifeFormError(
                400,
                "VALIDATION_ERROR",
                "baseline_sleep_hours and target_sleep_hours are required for sleep_duration scenario.",
            )
        delta_h = round(req.target_sleep_hours - req.baseline_sleep_hours, 2)
        total_delta_h = round(delta_h * days, 2)
        calc = {
            "daily_sleep_delta_hours": delta_h,
            "cumulative_sleep_delta_hours": total_delta_h,
            "target_sleep_hours": req.target_sleep_hours,
        }
        comparisons = [
            f"Target ({req.target_sleep_hours:.1f} h/night) vs. common general adult reference range of 7–9 hours/night."
        ]
        science = [
            "Sleep duration consistency supports daytime alertness, recovery, and readiness for daily physical activity."
        ]
        assumptions = (
            ["Compares target sleep duration directly against general adult 7–9 hour guidance."]
            if req.mode == "evidence_based"
            else [
                "Exploratory cumulative sleep-hour delta does not measure sleep stages, apnea, or circadian timing.",
            ]
        )
        cannot_predict = [
            "Cannot diagnose sleep disorders or guarantee energy, mood, or metabolic changes.",
        ]
        refs = [WHO_ACTIVITY_REF]

    else:  # calorie_balance
        if req.daily_calorie_delta_kcal is None:
            raise LifeFormError(400, "VALIDATION_ERROR", "daily_calorie_delta_kcal is required for calorie_balance scenario.")
        total_kcal = round(req.daily_calorie_delta_kcal * days, 1)
        # Static Hall/Wishnofsky textbook reference bounds ONLY as rough illustrative range in exploratory mode
        rough_kg_static = round(total_kcal / 7700.0, 2)
        calc = {
            "daily_energy_delta_kcal": req.daily_calorie_delta_kcal,
            "cumulative_energy_delta_kcal": total_kcal,
            "illustrative_static_mass_equivalent_kg": rough_kg_static if req.mode == "exploratory" else "omitted_in_evidence_mode",
        }
        comparisons = [
            "Evidence mode reports exact energy arithmetic only; body-weight trajectories depend on dynamic metabolic adaptation."
        ]
        science = [
            "Sustained energy imbalance relates to weight direction over time, though resting energy expenditure adapts dynamically as body mass changes."
        ]
        assumptions = (
            ["Reports exact kcal × days energy arithmetic without assuming linear weight loss."]
            if req.mode == "evidence_based"
            else [
                "Exploratory static mass equivalent uses ~7,700 kcal/kg as a rough upper-bound illustration only—real human weight curves flatten over time."
            ]
        )
        cannot_predict = [
            "Cannot predict exact body weight on day N or body composition (fat vs. lean mass).",
            "Does not account for medical conditions, medications, hydration shifts, or hormonal factors.",
        ]
        refs = [WHO_ACTIVITY_REF]

    return WhatIfResponse(
        scenario_type=req.scenario_type,
        mode=req.mode,
        duration_days=days,
        calculated_metrics=calc,
        guideline_comparisons=comparisons,
        scientific_context=science,
        historical_context=hist_summary,
        assumptions=assumptions,
        cannot_predict=cannot_predict,
        references=refs,
        disclaimer=(
            "Educational lifestyle exploration only. Not a medical diagnosis, treatment plan, "
            "or clinical outcome prediction."
        ),
    )
