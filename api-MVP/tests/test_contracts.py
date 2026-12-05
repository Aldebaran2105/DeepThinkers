from fastapi.testclient import TestClient

from app.core.security import hash_password, issue_access_token
from app.main import app
from app.modules.models import Role, User


def test_health_and_openapi_contracts():
    client = TestClient(app)
    assert client.get("/health/live").json() == {"status": "ok"}
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    for path in ("/api/v1/auth/login", "/api/v1/auth/refresh", "/api/v1/branches",
                  "/api/v1/graph", "/api/v1/telemetry/yolo", "/api/v1/telemetry/wavetec",
                  "/api/v1/dashboard/summary", "/api/v1/simulations/queue",
                  "/api/v1/optimization/resources", "/api/v1/recommendations",
                  "/api/v1/analytics/occupancy", "/api/v1/analytics/queues",
                  "/api/v1/analytics/savings", "/api/v1/analytics/privacy", "/api/v1/audit"):
        assert path in paths


def test_scientific_modules_are_explicitly_not_available(client):
    api, factory = client
    with factory() as db:
        user = User(email="analyst@example.com", full_name="Analyst",
                    password_hash=hash_password("long-test-password"), role=Role.ANALYST)
        db.add(user)
        db.commit()
        token = issue_access_token(user.id, user.role.value)
    response = api.post("/api/v1/predictions/demand", json={
        "branch_id": "00000000-0000-0000-0000-000000000001", "horizon_minutes": 60,
    }, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["source"] == "unavailable"
    assert response.json()["status"] == "unavailable"
