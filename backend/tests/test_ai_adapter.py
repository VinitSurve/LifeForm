"""Controlled AI explanation adapter tests."""


def test_ai_explain_separates_provenance_layers(auth_client):
    res = auth_client.post(
        "/api/v1/ai/explain",
        json={
            "question": "How do my verified and unverified glucose values compare?",
            "topic": "lab_result",
            "context_metrics": [
                {
                    "metric_type": "fasting_glucose_mg_dl",
                    "value": 92,
                    "unit": "mg/dL",
                    "recorded_at": "2027-01-01T08:00:00Z",
                    "source": "Confirmed Lab",
                    "verification_status": "user_verified",
                },
                {
                    "metric_type": "fasting_glucose_mg_dl",
                    "value": 108,
                    "unit": "mg/dL",
                    "recorded_at": "2027-01-10T08:00:00Z",
                    "source": "Scan_02.png",
                    "verification_status": "unverified_ocr",
                },
            ],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert len(body["user_provided_facts"]) == 1
    assert len(body["extracted_unverified_values"]) == 1
    assert len(body["reference_information"]) >= 1
    assert "does not diagnose" in body["safety_notice"]
