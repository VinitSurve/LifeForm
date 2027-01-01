"""Health, OpenAPI, and shared contract tests."""


def test_health_endpoint(anon_client):
    res = anon_client.get("/api/v1/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "service": "lifeform-api", "version": "v1"}
    assert "X-Request-Id" in res.headers


def test_contracts_endpoint(anon_client):
    res = anon_client.get("/api/v1/meta/contracts")
    assert res.status_code == 200
    body = res.json()
    assert body["apiVersion"] == "v1"
    assert "evidence_based" in body["enums"]["simulationMode"]
    assert "unverified_ocr" in body["enums"]["verificationStatus"]


def test_openapi_schema_served(anon_client):
    res = anon_client.get("/api/v1/openapi.json")
    assert res.status_code == 200
    assert "/api/v1/analytics/baselines" in res.json()["paths"]
