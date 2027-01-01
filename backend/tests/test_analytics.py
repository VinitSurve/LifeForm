"""Deterministic analytics, BMI context, and insufficient-data guard tests."""


def test_bmi_context_includes_limitations(auth_client):
    res = auth_client.post(
        "/api/v1/analytics/baselines",
        json={"height_cm": 175, "weight_kg": 70, "measurements": []},
    )
    assert res.status_code == 200
    bmi = res.json()["bmi_context"]
    assert bmi["bmi"] == 22.86
    assert "does not distinguish" in bmi["limitations"]


def test_insufficient_data_does_not_fabricate_trend(auth_client):
    res = auth_client.post(
        "/api/v1/analytics/baselines",
        json={
            "measurements": [
                {
                    "metric_type": "fasting_glucose_mg_dl",
                    "value": 92,
                    "unit": "mg/dL",
                    "recorded_at": "2027-01-01T08:00:00Z",
                    "source": "Synthetic Lab",
                    "verification_status": "user_verified",
                },
                {
                    "metric_type": "fasting_glucose_mg_dl",
                    "value": 96,
                    "unit": "mg/dL",
                    "recorded_at": "2027-01-05T08:00:00Z",
                    "source": "Synthetic Lab",
                    "verification_status": "user_verified",
                },
            ]
        },
    )
    assert res.status_code == 200
    summary = res.json()["summaries"][0]
    assert summary["trend_direction"] == "insufficient_data"
    assert summary["trend_slope_per_day"] is None
    assert summary["data_completeness"] == "insufficient"


def test_increasing_trend_detected_across_four_points(auth_client):
    res = auth_client.post(
        "/api/v1/analytics/baselines",
        json={
            "measurements": [
                {"metric_type": "daily_steps", "value": 4000, "unit": "steps", "recorded_at": "2027-01-01T10:00:00Z", "source": "Watch", "verification_status": "device_imported"},
                {"metric_type": "daily_steps", "value": 5200, "unit": "steps", "recorded_at": "2027-01-02T10:00:00Z", "source": "Watch", "verification_status": "device_imported"},
                {"metric_type": "daily_steps", "value": 6400, "unit": "steps", "recorded_at": "2027-01-03T10:00:00Z", "source": "Watch", "verification_status": "device_imported"},
                {"metric_type": "daily_steps", "value": 7800, "unit": "steps", "recorded_at": "2027-01-04T10:00:00Z", "source": "Watch", "verification_status": "device_imported"},
            ]
        },
    )
    assert res.status_code == 200
    summary = res.json()["summaries"][0]
    assert summary["trend_direction"] == "increasing"
    assert summary["trend_slope_per_day"] > 0
    assert summary["delta_from_previous"] == 1400.0
