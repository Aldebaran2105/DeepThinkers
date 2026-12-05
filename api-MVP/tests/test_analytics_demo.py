from datetime import UTC, datetime, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.dependencies import current_user
from app.modules.models import (Branch, BranchStatus, OccupancyEstimate, Recommendation, Region,
                                TelemetryEvent)
from app.modules.analytics.router import router as analytics_router
from app.modules.demo.router import router as demo_router


def test_analytics_unavailable_contract_shape():
    app = FastAPI()
    app.include_router(analytics_router)
    app.dependency_overrides[current_user] = lambda: object()
    client = TestClient(app)
    for path in ("/analytics/opportunity", "/analytics/savings", "/analytics/model-performance"):
        result = client.get(path).json()
        assert result["available"] is False
        assert result["status"] == "unavailable"
        assert result["value"] is None
        assert result["unit"]
        assert result["time"] is None
        assert result["provenance"]["source"] == "unavailable"


def test_database_analytics_report_empty_history(client):
    api, _ = client
    api.app.dependency_overrides[current_user] = lambda: object()
    for path in ("/api/v1/analytics/occupancy", "/api/v1/analytics/queues",
                 "/api/v1/analytics/privacy"):
        response = api.get(path)
        assert response.status_code == 200
        result = response.json()
        assert result["available"] is False
        assert result["status"] == "unavailable"
        assert result["value"] is None


def test_analytics_series_filters_granularity_and_dashboard_provenance(client):
    api, sessions = client
    api.app.dependency_overrides[current_user] = lambda: object()
    at = datetime(2026, 12, 5, 12, tzinfo=UTC)
    with sessions() as db:
        region = Region(name="Analytics test")
        db.add(region)
        db.flush()
        branches = [Branch(code=f"AT{i}", name=f"Branch {i}", address="test", region_id=region.id,
                           capacity=20, is_simulated=True) for i in range(2)]
        db.add_all(branches)
        db.flush()
        first, second = branches
        db.add_all([
            BranchStatus(branch_id=first.id, physical_occupancy=5, waiting_customers=2,
                         staff_present=3, operational_state="available", data_source="simulated",
                         updated_at=at),
            BranchStatus(branch_id=second.id, physical_occupancy=7, waiting_customers=1,
                         staff_present=4, operational_state="available", data_source="camera",
                         updated_at=at),
        ])
        db.add_all([
            OccupancyEstimate(branch_id=first.id, state={"physical": 4, "waiting": 1, "serving": 2,
                                "synthetic": True, "health": "HEALTHY"}, uncertainty={}, warmup=False,
                              observed_at=at, estimator="test"),
            OccupancyEstimate(branch_id=first.id, state={"physical": 6, "waiting": 2, "serving": 3,
                                "synthetic": True, "health": "HEALTHY"}, uncertainty={}, warmup=False,
                              observed_at=at + timedelta(seconds=30), estimator="test"),
            OccupancyEstimate(branch_id=second.id, state={"physical": 8, "waiting": 0, "serving": 1,
                                "synthetic": False, "health": "HEALTHY"}, uncertainty={}, warmup=False,
                              observed_at=at, estimator="test"),
        ])
        # More than the old global 500-row cap: the true latest for each branch must survive.
        db.add(TelemetryEvent(branch_id=second.id, source="wavetec", observed_at=at,
                              payload={"waiting_tickets": 9, "average_wait_seconds": 90},
                              is_simulated=False, source_mode="live"))
        db.add_all(TelemetryEvent(branch_id=first.id, source="wavetec", observed_at=at + timedelta(seconds=i + 1),
                                  payload={"waiting_tickets": i, "average_wait_seconds": i * 10},
                                  is_simulated=True, source_mode="mock") for i in range(501))
        db.commit()

    occupancy = api.get("/api/v1/analytics/occupancy", params={"branch_id": str(first.id),
                         "from": at.isoformat(), "to": (at + timedelta(minutes=1)).isoformat(),
                         "granularity": "minute"}).json()
    assert occupancy["available"] and occupancy["synthetic"] is True
    assert len(occupancy["series"]) == 1
    assert occupancy["series"][0]["sample_count"] == 2
    assert occupancy["series"][0]["state"]["physical"] == 5

    queues = api.get("/api/v1/analytics/queues", params={"branch_id": str(second.id),
                      "from": at.isoformat(), "to": at.isoformat()}).json()
    assert queues["available"] is True
    assert queues["synthetic"] is False
    assert queues["series"][0]["payload"]["waiting_tickets"] == 9

    dashboard = api.get("/api/v1/dashboard/summary").json()
    assert dashboard["physical_occupancy_people"] == 12
    assert dashboard["pending_tickets"] == 9 + 500
    assert dashboard["average_wait_seconds"] == (90 + 5000) / 2
    assert dashboard["metrics"]["occupancy"]["provenance"]["source"] == "mixed"
    assert dashboard["metrics"]["pending_tickets"]["provenance"]["source"] == "mixed"
    assert dashboard["metrics"]["average_wait"]["provenance"]["source"] == "mixed"


def test_dashboard_simulated_cost_proxy_assumptions(client):
    api, sessions = client
    api.app.dependency_overrides[current_user] = lambda: object()
    with sessions() as db:
        db.add(Recommendation(kind="synthetic_staff_reallocation", status="proposed",
            content={"provenance": {"value_per_served_unit": 2.5}, "result": {
                "baseline_no_transfer": {"unserved_demand": 10},
                "optimized": {"unserved_demand": 4, "transfer_cost": 3}}}))
        db.commit()
    savings = api.get("/api/v1/dashboard/summary").json()["savings"]
    assert savings["status"] == "simulated"
    assert savings["baseline_cost_proxy"] == 25
    assert savings["optimized_cost_proxy"] == 13
    assert savings["potential_cost_reduction"] == 12
    assert savings["unserved_opportunity_penalty"] == 2.5
    assert savings["cost_of_idle_capacity"] is None
    assert savings["requires_human_approval"] is True
    assert savings["realized"] is False
    assert any("not observed revenue" in item for item in savings["assumptions"])


def test_demo_requires_auth_and_demo_mode(monkeypatch):
    app = FastAPI()
    app.include_router(demo_router)
    client = TestClient(app)
    monkeypatch.delenv("DEMO_MODE", raising=False)
    assert client.get("/demo/status").status_code == 401

    app.dependency_overrides[current_user] = lambda: object()
    client = TestClient(app)
    assert client.get("/demo/status").status_code == 404
    monkeypatch.setenv("DEMO_MODE", "true")
    status = client.get("/demo/status")
    assert status.status_code == 200
    assert status.json()["assets"] == []
    assert client.get("/demo/assets").json()["assets"] == []
