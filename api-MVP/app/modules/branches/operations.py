from datetime import UTC, datetime
from math import isfinite
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.models import Branch, OccupancyEstimate, TelemetryEvent


class Reading(BaseModel):
    observed_at: datetime
    synthetic: bool


class YoloReading(Reading):
    people_count: int | float | None


class WavetecReading(Reading):
    waiting_tickets: int | None
    average_wait_seconds: float | None


class KalmanReading(Reading):
    estimated_people: float | None
    warmup: bool
    health: str | None


class Pilot(BaseModel):
    assets: list[object] = Field(default_factory=list, max_length=0)


class BranchOperations(BaseModel):
    branch_id: UUID
    yolo: YoloReading | None
    wavetec: WavetecReading | None
    kalman: KalmanReading | None
    pilot: Pilot | None


SYNTHETIC_MODES = {"mock", "simulated", "synthetic", "image_replay", "video_replay"}


def _synthetic(payload: dict, *sources: str | None) -> bool:
    return any(payload.get(flag) is True for flag in ("synthetic", "is_simulated", "simulated", "mock")) or any(
        isinstance(source, str) and source.strip().lower() in SYNTHETIC_MODES
        for source in (*sources, payload.get("source_mode"), payload.get("source"))
    )


def _utc(value: datetime) -> datetime:
    # SQLite drops timezone info from UTC timestamps; PostgreSQL returns aware timestamps.
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


def _number(value: object) -> int | float | None:
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, float) and isfinite(value) and value >= 0:
        return value
    return None


def _latest_event(db: Session, branch_id: UUID, source: str) -> TelemetryEvent | None:
    return db.scalar(select(TelemetryEvent).where(
        TelemetryEvent.branch_id == branch_id, TelemetryEvent.source == source,
    ).order_by(TelemetryEvent.observed_at.desc(), TelemetryEvent.id.desc()).limit(1))


def read_operations(db: Session, branch: Branch, pilot_branch_code: str) -> BranchOperations:
    yolo_event = _latest_event(db, branch.id, "yolo")
    yolo = None
    if yolo_event is not None:
        payload = yolo_event.payload
        count = payload.get("people_count")
        observed = payload.get("observed")
        # The operational simulator stores its measured camera count under observed.N.
        if "people_count" not in payload and isinstance(observed, dict):
            count = observed.get("N")
        if payload.get("valid") is False or payload.get("connected") is False:
            count = None
        yolo = YoloReading(people_count=_number(count), observed_at=_utc(yolo_event.observed_at),
                           synthetic=yolo_event.is_simulated or _synthetic(payload, yolo_event.source_mode))

    queue_event = _latest_event(db, branch.id, "wavetec")
    wavetec = None
    if queue_event is not None:
        payload = queue_event.payload
        tickets = payload.get("waiting_tickets")
        wavetec = WavetecReading(waiting_tickets=tickets if type(tickets) is int and tickets >= 0 else None,
                                 average_wait_seconds=_number(payload.get("average_wait_seconds")),
                                 observed_at=_utc(queue_event.observed_at),
                                 synthetic=queue_event.is_simulated or _synthetic(payload, queue_event.source_mode))

    estimate = db.scalar(select(OccupancyEstimate).where(OccupancyEstimate.branch_id == branch.id)
                         .order_by(OccupancyEstimate.observed_at.desc(), OccupancyEstimate.id.desc()).limit(1))
    kalman = None
    if estimate is not None:
        health = estimate.state.get("health")
        kalman = KalmanReading(estimated_people=_number(estimate.state.get("physical")),
                               observed_at=_utc(estimate.observed_at), warmup=estimate.warmup,
                               health=health if isinstance(health, str) else None,
                               synthetic=(estimate.estimator.lower() == "kalman_mock"
                                          or _synthetic(estimate.state)))

    return BranchOperations(branch_id=branch.id, yolo=yolo, wavetec=wavetec, kalman=kalman,
                            pilot=Pilot() if pilot_branch_code and branch.code == pilot_branch_code else None)
