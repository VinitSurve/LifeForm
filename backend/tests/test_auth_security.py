"""Authentication and error-convention security tests."""


def test_protected_endpoints_reject_missing_auth(anon_client):
    for method, path, kwargs in [
        ("post", "/api/v1/analytics/baselines", {"json": {"measurements": []}}),
        ("post", "/api/v1/simulator/what-if", {"json": {"scenario_type": "sugar_intake", "mode": "evidence_based", "daily_added_sugar_g": 30}}),
        ("post", "/api/v1/ai/explain", {"json": {"question": "What does HbA1c mean?", "topic": "lab_result"}}),
    ]:
        res = getattr(anon_client, method)(path, **kwargs)
        assert res.status_code == 401
        err = res.json()
        assert err["error_code"] == "UNAUTHORIZED"
        assert "request_id" in err


def test_invalid_bearer_token_rejected(anon_client):
    res = anon_client.post(
        "/api/v1/analytics/baselines",
        headers={"Authorization": "Bearer not-a-real-jwt"},
        json={"measurements": []},
    )
    assert res.status_code == 401
    assert res.json()["error_code"] == "UNAUTHORIZED"
