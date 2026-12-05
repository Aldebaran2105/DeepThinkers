from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.core.config import settings
from app.core.security import issue_access_token
from app.modules.models import Branch, BranchStatus, OccupancyEstimate, Region, TelemetryEvent, User

AT = datetime(2026, 12, 5, 12, tzinfo=UTC)


def path(branch_id):
    return f"/api/v1/branches/{branch_id}/operations"


@pytest.fixture
def operations(client, monkeypatch):
    api, sessions = client
    monkeypatch.setattr(settings, "secret_key", "test-only-local-secret-at-least-32-characters")
    monkeypatch.setattr(settings, "blb_pilot_branch_code", "")
    with sessions() as db:
        region = Region(name="Operations")
        db.add(region)
        db.flush()
        first = Branch(code="OPS-1", name="Operations branch", address="Test", region_id=region.id,
                       capacity=20, is_simulated=True)
        second = Branch(code="ops-1", name="Other branch", address="Test", region_id=region.id,
                        capacity=20, is_simulated=False)
        user = User(email="operations@example.com", full_name="Operations analyst",
                    password_hash="unused")
        db.add_all([first, second, user])
        db.commit()
    headers = {"Authorization": f"Bearer {issue_access_token(user.id, user.role.value)}"}
    return api, sessions, headers, first.id, second.id


def test_operations_authentication_and_unknown_branch(operations):
    api, _, headers, branch_id, _ = operations
    assert api.get(path(branch_id)).status_code == 401
    assert api.get(path(branch_id), headers={"Authorization": "Bearer invalid"}).status_code == 401
    assert api.get(path(uuid4()), headers=headers).status_code == 404


def test_operations_nulls_and_exact_pilot_branch(operations, monkeypatch):
    api, sessions, headers, branch_id, other_id = operations
    with sessions() as db:
        # BranchStatus can have values without any stored observations.
        db.add(BranchStatus(branch_id=branch_id, physical_occupancy=12, waiting_customers=4))
        db.commit()

    empty = {"branch_id": str(branch_id), "yolo": None, "wavetec": None, "kalman": None, "pilot": None}
    assert api.get(path(branch_id), headers=headers).json() == empty
    monkeypatch.setattr(settings, "blb_pilot_branch_code", "OPS-1")
    assert api.get(path(branch_id), headers=headers).json() == {**empty, "pilot": {"assets": []}}
    assert api.get(path(other_id), headers=headers).json() == {**empty, "branch_id": str(other_id)}


def test_operations_latest_per_source_exposes_only_aggregates(operations):
    api, sessions, headers, branch_id, other_id = operations
    queue_at = AT + timedelta(seconds=10)
    kalman_at = AT + timedelta(seconds=20)
    with sessions() as db:
        db.add_all([
            TelemetryEvent(branch_id=branch_id, source="yolo", observed_at=AT,
                           payload={"people_count": 0, "raw_frame": "private", "detections": [[1, 2]]},
                           source_mode="LIVE_CAMERA", is_simulated=False),
            TelemetryEvent(branch_id=branch_id, source="wavetec", observed_at=queue_at,
                           payload={"waiting_tickets": 0, "average_wait_seconds": 0, "source": "simulated"},
                           is_simulated=False),
            OccupancyEstimate(branch_id=branch_id, observed_at=kalman_at, estimator="kalman_mock",
                              state={"physical": 7.25, "health": "WARMING_UP", "q": 3},
                              uncertainty={"physical_variance": 2}, warmup=True),
            TelemetryEvent(branch_id=branch_id, source="yolo", observed_at=AT - timedelta(seconds=1),
                           payload={"people_count": 18}, is_simulated=True),
            TelemetryEvent(branch_id=branch_id, source="wavetec", observed_at=AT,
                           payload={"waiting_tickets": 11, "average_wait_seconds": 300}),
            OccupancyEstimate(branch_id=branch_id, observed_at=AT, estimator="kalman_mock",
                              state={"physical": 20}, uncertainty={}, warmup=False),
            TelemetryEvent(branch_id=other_id, source="yolo", observed_at=kalman_at,
                           payload={"people_count": 19}),
            TelemetryEvent(branch_id=other_id, source="wavetec", observed_at=kalman_at,
                           payload={"waiting_tickets": 22}),
            OccupancyEstimate(branch_id=other_id, observed_at=kalman_at + timedelta(seconds=1),
                              state={"physical": 21}, uncertainty={}, warmup=False),
        ])
        db.commit()

    response = api.get(path(branch_id), headers=headers)
    assert response.status_code == 200
    assert response.json() == {
        "branch_id": str(branch_id), "pilot": None,
        "yolo": {"people_count": 0, "observed_at": "2026-12-05T12:00:00Z", "synthetic": False},
        "wavetec": {"waiting_tickets": 0, "average_wait_seconds": 0,
                    "observed_at": "2026-12-05T12:00:10Z", "synthetic": True},
        "kalman": {"estimated_people": 7.25, "observed_at": "2026-12-05T12:00:20Z",
                   "synthetic": True, "warmup": True, "health": "WARMING_UP"},
    }


def test_operations_handles_mock_observation_and_later_camera_outage(operations):
    api, sessions, headers, branch_id, _ = operations
    with sessions() as db:
        db.add_all([
            TelemetryEvent(branch_id=branch_id, source="yolo", observed_at=AT,
                           payload={"observed": {"N": 8.5}, "valid": True, "connected": True},
                           source_mode="MOCK", is_simulated=False),
            TelemetryEvent(branch_id=branch_id, source="wavetec", observed_at=AT,
                           payload={"waiting_tickets": 1}, is_simulated=True),
            OccupancyEstimate(branch_id=branch_id, observed_at=AT, estimator="kalman",
                              state={"source_mode": "mock", "physical": 0}, uncertainty={}, warmup=False),
        ])
        db.commit()

    data = api.get(path(branch_id), headers=headers).json()
    assert data["yolo"] == {"people_count": 8.5, "observed_at": "2026-12-05T12:00:00Z", "synthetic": True}
    assert data["wavetec"] == {"waiting_tickets": 1, "average_wait_seconds": None,
                               "observed_at": "2026-12-05T12:00:00Z", "synthetic": True}
    assert data["kalman"] == {"estimated_people": 0, "observed_at": "2026-12-05T12:00:00Z",
                              "synthetic": True, "warmup": False, "health": None}

    with sessions() as db:
        db.add(TelemetryEvent(branch_id=branch_id, source="yolo", observed_at=AT + timedelta(seconds=1),
                              payload={"observed": None, "valid": False, "connected": False,
                                       "synthetic": True, "frame": "private"}))
        db.commit()

    data = api.get(path(branch_id), headers=headers).json()
    assert data["yolo"] == {"people_count": None, "observed_at": "2026-12-05T12:00:01Z", "synthetic": True}


@pytest.mark.parametrize("mode", ["IMAGE_REPLAY", "video_replay"])
def test_operations_replay_is_synthetic(operations, mode):
    api, sessions, headers, branch_id, _ = operations
    with sessions() as db:
        db.add(TelemetryEvent(branch_id=branch_id, source="yolo", observed_at=AT,
                              payload={"people_count": 2}, source_mode=mode, is_simulated=False))
        db.commit()
    result = api.get(path(branch_id), headers=headers).json()
    assert result["yolo"] == {"people_count": 2, "observed_at": "2026-12-05T12:00:00Z", "synthetic": True}
    assert result["wavetec"] is None
    assert result["kalman"] is None
