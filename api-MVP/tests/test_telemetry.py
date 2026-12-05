from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from app.core.config import settings
from app.modules.models import Branch, BranchStatus, Camera, Region, TelemetryEvent


def test_yolo_ingestion_requires_sensor_secret_and_updates_raw_status(client):
    api, factory = client
    with factory() as db:
        region = Region(name="Telemetry Region")
        db.add(region)
        db.flush()
        branch = Branch(code="TEL-1", name="Telemetry Branch", address="Lima",
                        region_id=region.id, capacity=20, opportunity_score=0.2,
                        is_simulated=False)
        db.add(branch)
        db.flush()
        camera = Camera(branch_id=branch.id, external_ref="CAM-TEL-1")
        db.add(camera)
        db.commit()
        branch_id, camera_id = str(branch.id), str(camera.id)

    event_id = str(uuid4())
    timestamp = datetime.now(UTC).isoformat()
    payload = {"event_id": event_id, "branch_id": branch_id, "camera_id": camera_id,
               "timestamp": timestamp, "interval_seconds": 5, "people_count": 21,
               "entries": 3, "exits": 1, "confidence": 0.9, "sensor_quality": 0.8}
    unauthorized = api.post("/api/v1/telemetry/yolo", json=payload,
                             headers={"X-Sensor-Key": "wrong"})
    assert unauthorized.status_code == 401
    accepted = api.post("/api/v1/telemetry/yolo", json=payload,
                        headers={"X-Sensor-Key": settings.sensor_api_key})
    assert accepted.status_code == 202
    assert accepted.json()["occupancy_estimate"] == "unavailable"
    duplicate = api.post("/api/v1/telemetry/yolo", json=payload,
                         headers={"X-Sensor-Key": settings.sensor_api_key})
    assert duplicate.status_code == 202
    assert duplicate.json()["duplicate"] is True
    conflict_payload = {**payload, "people_count": 22}
    conflict = api.post("/api/v1/telemetry/yolo", json=conflict_payload,
                        headers={"X-Sensor-Key": settings.sensor_api_key})
    assert conflict.status_code == 409

    late_payload = {**payload, "event_id": str(uuid4()),
                    "timestamp": (datetime.now(UTC) - timedelta(minutes=30)).isoformat(),
                    "people_count": 2}
    late = api.post("/api/v1/telemetry/yolo", json=late_payload,
                    headers={"X-Sensor-Key": settings.sensor_api_key})
    assert late.status_code == 202 and late.json()["late"] is True

    with factory() as db:
        status = db.get(BranchStatus, UUID(branch_id))
        event = db.query(TelemetryEvent).filter_by(source_event_id=UUID(event_id)).one()
        assert status.physical_occupancy == 21
        assert status.operational_state == "saturated"
        assert event.is_simulated is False
        assert event.interval_seconds == 5
