from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest
from neo4j.exceptions import ServiceUnavailable
from pydantic import ValidationError
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.database.postgres import Base
from app.modules.models import (
    Branch,
    BranchStatus,
    BranchSupport,
    OccupancyEstimate,
    OptimizationRun,
    Recommendation,
    Region,
)
from app.modules.optimization import commercial
from app.modules.optimization.commercial import CommercialRequest, run_commercial_scenario
from app.modules.predictions.commercial import CommercialAssumptions, calculate_commercial_load
from app.modules.predictions.results import SageMakerRefreshState, SageMakerSnapshot, read_snapshot


@pytest.fixture
def commercial_data():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        region = Region(name="Lima")
        donor = Branch(code="LIM-001", name="Agencia San Isidro", address="Lima", region=region, capacity=20)
        recipient = Branch(code="LIM-002", name="Agencia Miraflores", address="Lima", region=region, capacity=20)
        db.add_all([donor, recipient])
        db.flush()
        now = datetime.now(UTC)
        db.add_all([
            BranchStatus(branch_id=donor.id, physical_occupancy=3, staff_present=3,
                         waiting_customers=0, data_source="MOCK"),
            BranchStatus(branch_id=recipient.id, physical_occupancy=20, staff_present=1,
                         waiting_customers=2, customers_in_service=1, virtual_tickets=100,
                         data_source="MOCK"),
            OccupancyEstimate(branch_id=recipient.id, state={"physical": 20}, warmup=False,
                              observed_at=now - timedelta(minutes=1), uncertainty={}),
            OccupancyEstimate(branch_id=recipient.id,
                              state={"physical": 5.5, "health": "HEALTHY", "synthetic": True},
                              warmup=False, observed_at=now, uncertainty={}),
            BranchSupport(source_branch_id=donor.id, target_branch_id=recipient.id,
                          distance_km=1, travel_time_minutes=10, transfer_cost=1,
                          max_transferable_staff=1),
        ])
        db.commit()
        yield db, donor.id, recipient.id
    engine.dispose()


def _snapshot(donor, recipient):
    return {
        "snapshot_id": "test", "as_of": "2025-10-01", "expected_count": 9999,
        "prediction_month": "2025-10", "assignment": "simulated",
        "branches": [{"id_sede": "si", "branch_id": str(donor), "total_estimado": 0},
                     {"id_sede": "mi", "branch_id": str(recipient), "total_estimado": 200},
                     {"id_sede": "at", "branch_id": None, "total_estimado": 9799}],
    }


def _request(**changes):
    return CommercialRequest.model_validate({
        "capture_rate": 0.5, "in_person_share": 0.5, "visits_per_in_person_capture": 2,
        "operating_days": 10, "operating_minutes_per_day": 60, "horizon_minutes": 60,
        "minutes_per_visit": 10, "budget": 1, **changes,
    })


def test_converts_credit_potential_before_capacity_and_gap():
    load = calculate_commercial_load(200, _request(), staff_present=1, pending_customers=3,
                                     physical_capacity=20, occupancy_people=5.5)
    assert load["modeled_captures_month"] == 100
    assert load["modeled_in_person_visits_month"] == 100
    assert load["expected_visits_horizon"] == 10
    assert load["total_workload_visits"] == 13
    assert load["service_capacity_visits"] == 6
    assert load["occupancy_headroom_people"] == 14.5
    assert load["gap_visits"] == 7
    assert load["priority"] == "high"
    assert calculate_commercial_load(200)["gap_visits"] is None
    assert calculate_commercial_load(200, _request(capture_rate=0))["expected_visits_horizon"] == 0
    with pytest.raises(ValidationError):
        CommercialAssumptions(capture_rate=1.1)
    with pytest.raises(ValidationError):
        _request(horizon_minutes=61)


def test_published_history_reaches_simpy_and_solver_without_writes(commercial_data, monkeypatch):
    db, donor, recipient = commercial_data
    monkeypatch.setattr(commercial, "driver", None)
    snapshot = _snapshot(donor, recipient)
    result = run_commercial_scenario(db, snapshot, _request())
    assert result == run_commercial_scenario(db, snapshot, _request())
    assert result["mode"] == "historical_simulation" and result["executed"] is False
    assert result["snapshot"]["prediction_month"] == "2025-10"
    assert result["support_graph"]["source"] == "postgresql_fallback"
    assert result["excluded_branches"][0]["reason"] == "branch_unmapped"
    recipient_result = next(b for b in result["branches"] if b["branch_id"] == str(recipient))
    assert recipient_result["load"]["pending_customers"] == 3
    assert recipient_result["load"]["expected_visits_horizon"] == 10
    assert recipient_result["load"]["occupancy_source"] == "occupancy_estimate"
    assert recipient_result["simpy_baseline"]["remaining_waiting"] >= 0
    optimized = result["optimization"]
    assert optimized["transfers"][0]["staff"] == 1
    assert optimized["optimized"]["served_demand"] == 12
    assert optimized["baseline_no_transfer"]["served_demand"] == 6
    assert db.get(BranchStatus, recipient).staff_present == 1
    for model in (OptimizationRun, Recommendation):
        assert db.scalar(select(func.count()).select_from(model)) == 0


def test_neo4j_preferred_and_directed(commercial_data, monkeypatch):
    db, donor, recipient = commercial_data
    graph = MagicMock()
    graph_run = graph.session.return_value.__enter__.return_value.run
    graph_run.return_value.data.return_value = [
        {"origin": str(donor), "target": None},
        {"origin": str(recipient), "target": str(donor), "max_staff": 1,
         "travel_minutes": 1, "cost": 1},
    ]
    monkeypatch.setattr(commercial, "driver", graph)
    result = run_commercial_scenario(db, _snapshot(donor, recipient), _request())
    assert result["support_graph"] == {"source": "neo4j", "fallback_reason": None, "edge_count": 1}
    assert result["optimization"]["transfers"] == []  # No reverse edge invented or SQL union.
    assert graph_run.call_args.kwargs["ids"] == sorted([str(donor), str(recipient)])
    graph_run.side_effect = ServiceUnavailable("offline")
    result = run_commercial_scenario(db, _snapshot(donor, recipient), _request())
    assert result["support_graph"]["fallback_reason"] == "neo4j_unavailable"


def test_missing_inputs_do_not_create_zero_estimates(commercial_data, monkeypatch):
    db, donor, recipient = commercial_data
    monkeypatch.setattr(commercial, "driver", None)
    assert run_commercial_scenario(db, None, _request())["reason"] == "published_snapshot_unavailable"
    status = db.get(BranchStatus, recipient)
    status.staff_present = None
    db.flush()
    result = run_commercial_scenario(db, _snapshot(donor, recipient), _request())
    row = next(b for b in result["branches"] if b["branch_id"] == str(recipient))
    assert row["load"]["gap_visits"] is None and row["simpy_baseline"] is None
    assert result["optimization"]["transfers"] == []


def test_reads_persisted_snapshot_with_ingestion_contract(commercial_data, monkeypatch):
    from uuid import uuid4

    from app.modules.predictions.results import SageMakerBranchMapping

    db, donor, recipient = commercial_data
    monkeypatch.setattr(commercial, "driver", None)
    payload = _snapshot(donor, recipient)
    payload.pop("snapshot_id")
    for row in payload["branches"]:
        row.pop("branch_id")
    snapshot_id = uuid4()
    db.add(SageMakerSnapshot(id=snapshot_id, digest="c" * 64, payload=payload,
                             created_at=datetime.now(UTC)))
    db.flush()
    db.add_all([SageMakerRefreshState(id=1, snapshot_id=snapshot_id),
                SageMakerBranchMapping(external_id="si", branch_id=donor),
                SageMakerBranchMapping(external_id="mi", branch_id=recipient)])
    db.commit()
    response = run_commercial_scenario(db, read_snapshot(db), _request())
    assert response["status"] == "simulated"
    assert response["snapshot"]["snapshot_id"] == str(snapshot_id)
    assert response["optimization"]["transfers"][0]["target"] == str(recipient)
