import hmac
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.postgres import get_db
from app.modules.models import Branch, BranchStatus, Camera, TelemetryEvent
from app.integrations.wavetec import MockWavetecProvider

router = APIRouter(prefix="/telemetry", tags=["telemetry"])


def validate_sensor_key(x_sensor_key: str | None):
    if not settings.sensor_api_key or not x_sensor_key or not hmac.compare_digest(settings.sensor_api_key, x_sensor_key):
        raise HTTPException(401, "Invalid sensor credentials")


class YoloTelemetry(BaseModel):
    event_id: UUID | None = None
    branch_id: UUID
    camera_id: UUID
    timestamp: datetime
    interval_seconds: float | None = Field(default=None, gt=0, le=3600)
    people_count: int = Field(ge=0, le=10000)
    entries: int | None = Field(default=None, ge=0, le=10000)
    exits: int | None = Field(default=None, ge=0, le=10000)
    # Kept only for compatibility; it is not interpreted as calibrated count uncertainty.
    confidence: float | None = Field(default=None, ge=0, le=1)
    sensor_quality: float = Field(ge=0, le=1)
    processing_latency_ms: float | None = Field(default=None, ge=0, le=60000)
    frames_processed: int | None = Field(default=None, ge=0, le=100000)
    frames_discarded: int | None = Field(default=None, ge=0, le=100000)
    source_mode: Literal["MOCK", "IMAGE_REPLAY", "LIVE_CAMERA", "VIDEO_REPLAY",
                         "live_camera", "video_replay", "image_replay"] = "LIVE_CAMERA"
    model_version: str | None = Field(default=None, max_length=100)


class WavetecTelemetry(BaseModel):
    branch_id: UUID
    timestamp: datetime
    waiting_tickets: int = Field(ge=0)
    active_services: int = Field(ge=0)
    virtual_tickets: int = Field(ge=0)
    completed_tickets: int = Field(ge=0)
    average_wait_seconds: float | None = Field(default=None, ge=0)
    average_service_seconds: float | None = Field(default=None, ge=0)
    active_desks: int = Field(ge=0)


def aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise HTTPException(422, "timestamp must include a timezone")
    return value.astimezone(UTC)


def persist(db: Session, branch_id: UUID, source: str, timestamp: datetime, payload: dict,
            quality: float | None, simulated: bool, *, event_id: UUID | None = None,
            source_mode: str | None = None, interval_seconds: float | None = None,
            processing_latency_ms: float | None = None, frames_processed: int | None = None,
            frames_discarded: int | None = None, model_version: str | None = None):
    branch = db.get(Branch, branch_id)
    if not branch:
        raise HTTPException(404, "Branch not found")
    if event_id:
        prior = db.scalar(select(TelemetryEvent).where(TelemetryEvent.source_event_id == event_id))
        if prior:
            prior_time = prior.observed_at if prior.observed_at.tzinfo else prior.observed_at.replace(tzinfo=UTC)
            if prior.branch_id != branch_id or prior.source != source or prior.payload != payload or prior_time != timestamp:
                raise HTTPException(409, "event_id was already used for a different event")
            return {"accepted": False, "duplicate": True, "late": timestamp < prior_time,
                    "event_id": str(event_id), "occupancy_estimate": "unavailable",
                    "branch_id": str(branch_id)}
    now = datetime.now(UTC)
    if timestamp > now + timedelta(minutes=5):
        raise HTTPException(422, "timestamp is too far in the future")
    late = timestamp < now - timedelta(minutes=10)
    simulated = simulated or (source_mode or "").lower() in {"mock", "image_replay", "video_replay"}
    event = TelemetryEvent(source_event_id=event_id, branch_id=branch_id, source=source,
        observed_at=timestamp, payload=payload, quality=quality, is_simulated=simulated,
        interval_seconds=interval_seconds, processing_latency_ms=processing_latency_ms,
        frames_processed=frames_processed, frames_discarded=frames_discarded,
        source_mode=source_mode, model_version=model_version)
    db.add(event)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        if event_id:
            prior = db.scalar(select(TelemetryEvent).where(TelemetryEvent.source_event_id == event_id))
            if prior:
                prior_time = prior.observed_at if prior.observed_at.tzinfo else prior.observed_at.replace(tzinfo=UTC)
                if prior.branch_id != branch_id or prior.source != source or prior.payload != payload or prior_time != timestamp:
                    raise HTTPException(409, "event_id was already used for a different event")
                return {"accepted": False, "duplicate": True, "late": late, "event_id": str(event_id),
                        "occupancy_estimate": "unavailable", "branch_id": str(branch_id)}
        raise
    status = db.get(BranchStatus, branch_id)
    status_time = status.updated_at if status else None
    if status_time and not status_time.tzinfo:
        status_time = status_time.replace(tzinfo=UTC)
    stale = status_time is not None and timestamp < status_time
    if not late and not stale:
        status = status or BranchStatus(branch_id=branch_id)
        db.add(status)
        if source == "yolo":
            status.physical_occupancy = payload["people_count"]
        else:
            status.waiting_customers = payload["waiting_tickets"]
            status.customers_in_service = payload["active_services"]
            status.virtual_tickets = payload["virtual_tickets"]
        status.operational_state = "unknown"
        if status.physical_occupancy is not None:
            status.operational_state = "saturated" if status.physical_occupancy >= branch.capacity else "available"
        status.data_source = "simulated" if simulated else source
        status.updated_at = timestamp
    db.commit()
    return {"accepted": True, "duplicate": False, "late": late, "stale": stale,
            "event_id": str(event_id) if event_id else None,
            "event_source": "simulated" if simulated else source,
            "occupancy_estimate": "unavailable", "branch_id": str(branch_id)}


@router.post("/yolo", status_code=202)
def yolo(payload: YoloTelemetry, x_sensor_key: str | None = Header(default=None), db: Session = Depends(get_db)):
    validate_sensor_key(x_sensor_key)
    camera = db.get(Camera, payload.camera_id)
    if not camera or camera.branch_id != payload.branch_id:
        raise HTTPException(404, "Camera is not registered for this branch")
    ts = aware(payload.timestamp)
    data = payload.model_dump(mode="json", exclude={"event_id", "branch_id", "camera_id", "timestamp"})
    return persist(db, payload.branch_id, "yolo", ts, data, payload.sensor_quality, False,
        event_id=payload.event_id, source_mode=payload.source_mode,
        interval_seconds=payload.interval_seconds, processing_latency_ms=payload.processing_latency_ms,
        frames_processed=payload.frames_processed, frames_discarded=payload.frames_discarded,
        model_version=payload.model_version)


@router.post("/wavetec", status_code=202)
def wavetec(payload: WavetecTelemetry, x_sensor_key: str | None = Header(default=None), db: Session = Depends(get_db)):
    validate_sensor_key(x_sensor_key)
    data = payload.model_dump(mode="json")
    return persist(db, payload.branch_id, "wavetec", aware(payload.timestamp), data, None, False)


def accept_simulated(db: Session, branch_id: UUID, source: str, timestamp: datetime, payload: dict, quality: float | None):
    return persist(db, branch_id, source, timestamp, payload, quality, True)


mock_wavetec = MockWavetecProvider()
