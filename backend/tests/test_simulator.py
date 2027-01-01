"""Two-Mode What If? simulator tests ensuring math accuracy & safety boundaries."""


def test_sugar_evidence_mode_exact_math_and_no_disease_claims(auth_client):
    res = auth_client.post(
        "/api/v1/simulator/what-if",
        json={
            "scenario_type": "sugar_intake",
            "mode": "evidence_based",
            "duration_days": 30,
            "daily_added_sugar_g": 60,
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["calculated_metrics"]["cumulative_sugar_g"] == 1800.0
    assert body["calculated_metrics"]["cumulative_sugar_kcal"] == 7200.0
    assert body["calculated_metrics"]["excess_above_25g_day_total_g"] == 1050.0
    assert len(body["cannot_predict"]) >= 1
    assert any("who.int" in r["url"] for r in body["references"])


def test_calorie_balance_separates_evidence_and_exploratory_modes(auth_client):
    ev = auth_client.post(
        "/api/v1/simulator/what-if",
        json={"scenario_type": "calorie_balance", "mode": "evidence_based", "duration_days": 30, "daily_calorie_delta_kcal": -300},
    ).json()
    ex = auth_client.post(
        "/api/v1/simulator/what-if",
        json={"scenario_type": "calorie_balance", "mode": "exploratory", "duration_days": 30, "daily_calorie_delta_kcal": -300},
    ).json()
    assert ev["calculated_metrics"]["illustrative_static_mass_equivalent_kg"] == "omitted_in_evidence_mode"
    assert isinstance(ex["calculated_metrics"]["illustrative_static_mass_equivalent_kg"], float)
