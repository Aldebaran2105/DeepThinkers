from app.core.dependencies import current_user
from app.modules.analytics import credit
from app.modules.models import Branch, BranchStatus, Region


def test_projection_is_additive_and_kept_separate_from_operations(client, monkeypatch):
    api, sessions = client
    api.app.dependency_overrides[current_user] = lambda: object()
    with sessions() as db:
        region = Region(name="Test region")
        db.add(region)
        db.flush()
        branch = Branch(code="T-OFF", name="Test agency", address="Test address",
                        region_id=region.id, capacity=20, is_simulated=True)
        db.add(branch)
        db.flush()
        db.add(BranchStatus(branch_id=branch.id, operational_state="available", physical_occupancy=5,
                            staff_present=2, data_source="MOCK"))
        branch_id = str(branch.id)
        db.commit()
    monkeypatch.setattr(credit.settings, "sagemaker_results_enabled", True)
    monkeypatch.setattr(credit, "read_demand", lambda _: {
        "snapshot_id": "test", "status": "available",
        "cohort_size": 100, "expected_count": 13, "as_of": "2025-09-30T00:00:00Z",
        "prediction_month": "2025-10", "assignment": "simulated", "model_version": "test",
        "branches": [{"branch_id": branch_id, "id_sede": "test", "clientes_asignados": 100,
                      "total_estimado": 13}],
    })
    summary = api.get("/api/v1/dashboard/summary").json()
    assert summary["credit_opportunity_total"] == 13
    assert summary["physical_occupancy_people"] == 5
    assert summary["credit_opportunity"]["historical_demo"] is True
    analytics = api.get("/api/v1/analytics/opportunity").json()
    assert analytics["expected_disbursement_rate"] == 0.13
    assert analytics["branches"][0]["opportunity_rank"] == 1
    node = api.get("/api/v1/graph").json()["nodes"][0]["data"]
    assert node["credit_prediction"]["total_estimado"] == 13
    assert node["occupancy"] == 5
    assert node["available_advisors"] == 2
