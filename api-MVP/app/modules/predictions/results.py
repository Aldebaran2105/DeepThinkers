"""Durable cache for SageMaker Processing predictions; reads never reach Amplify."""

import asyncio
import hashlib
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, String, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Mapped, Session, mapped_column
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings, settings
from app.database.postgres import Base, SessionLocal
from app.integrations.sagemaker_results import DemandResults, ResultsError, fetch_results
from app.modules.predictions.branch_mapping import resolve_branch_ids

logger = logging.getLogger(__name__)
SOURCE = "sagemaker_processing"
REFRESH_LOCK = 8389328277133


class SageMakerSnapshot(Base):
    __tablename__ = "sagemaker_demand_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    payload: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SageMakerRefreshState(Base):
    __tablename__ = "sagemaker_demand_refresh_state"
    __table_args__ = (CheckConstraint("id = 1", name="ck_sagemaker_refresh_singleton"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    snapshot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sagemaker_demand_snapshots.id"))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(48))
    verification: Mapped[str | None] = mapped_column(String(16))


class SageMakerBranchMapping(Base):
    __tablename__ = "sagemaker_branch_mapping"

    external_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    branch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("branches.id", ondelete="CASCADE"), unique=True)


def _read_active(db: Session) -> tuple[SageMakerRefreshState | None, SageMakerSnapshot | None]:
    row = db.execute(
        select(SageMakerRefreshState, SageMakerSnapshot)
        .outerjoin(SageMakerSnapshot, SageMakerRefreshState.snapshot_id == SageMakerSnapshot.id)
        .where(SageMakerRefreshState.id == 1)
        .execution_options(populate_existing=True)
    ).one_or_none()
    return (row[0], row[1]) if row is not None else (None, None)


def _utc(value: datetime | None) -> datetime | None:
    # SQLite in tests drops the timezone; all persisted instants are UTC.
    return value.replace(tzinfo=UTC) if value is not None and value.tzinfo is None else value


def _next_attempt(state: SageMakerRefreshState | None, cfg: Settings) -> datetime | None:
    if state is None:
        return None
    if state.last_error:
        return _utc(state.last_attempt_at) + timedelta(seconds=cfg.sagemaker_results_retry_seconds)
    if state.last_success_at is not None:
        return _utc(state.last_success_at) + timedelta(seconds=cfg.sagemaker_results_ttl_seconds)
    return None


def _status(state: SageMakerRefreshState | None, snapshot: SageMakerSnapshot | None, cfg: Settings) -> dict:
    last_success = _utc(state.last_success_at) if state else None
    is_fresh = last_success is not None and datetime.now(UTC) < (
        last_success + timedelta(seconds=cfg.sagemaker_results_ttl_seconds)
    )
    last_error = state.last_error if state else None
    if snapshot is None:
        status = "unavailable"
        reason = last_error or ("no_snapshot" if cfg.sagemaker_results_enabled else "disabled")
    else:
        status = "available" if is_fresh and not last_error else "stale"
        reason = last_error or (None if is_fresh else "ttl_expired")
    return {
        "status": status,
        "source": SOURCE,
        "enabled": cfg.sagemaker_results_enabled,
        "snapshot_id": str(snapshot.id) if snapshot else None,
        "last_attempt_at": _utc(state.last_attempt_at) if state else None,
        "last_success_at": last_success,
        "reason": reason,
        "verification": state.verification if state else None,
        "next_refresh_at": _next_attempt(state, cfg) if cfg.sagemaker_results_enabled else None,
    }


def read_status(db: Session, cfg: Settings = settings) -> dict:
    state, snapshot = _read_active(db)
    return _status(state, snapshot, cfg)


def _enrich(db: Session, snapshot: SageMakerSnapshot) -> dict:
    mapping = dict(db.execute(
        select(SageMakerBranchMapping.external_id, SageMakerBranchMapping.branch_id)
    ).all())
    # The verified catalog bridge covers existing deployments even before explicit links are seeded.
    used_ids = set(mapping.values())
    for external_id, branch_id in resolve_branch_ids(db).items():
        if external_id not in mapping and branch_id not in used_ids:
            mapping[external_id] = branch_id
            used_ids.add(branch_id)
    branches = []
    for branch in snapshot.payload["branches"]:
        uuid_value = mapping.get(branch["id_sede"])
        branches.append({**branch, "branch_id": str(uuid_value) if uuid_value else None})
    return {**snapshot.payload, "branches": branches, "snapshot_id": str(snapshot.id)}


def read_snapshot(db: Session) -> dict | None:
    """Return official payload + live branch UUIDs and snapshot_id, or None."""
    _, snapshot = _read_active(db)
    return _enrich(db, snapshot) if snapshot else None


def read_demand(db: Session) -> dict:
    state, snapshot = _read_active(db)
    return {**_status(state, snapshot, settings), **(_enrich(db, snapshot) if snapshot else {"branches": []})}


def _prepare_refresh(db: Session, force: bool, cfg: Settings):
    # One writer across processes, without blocking readers or other refresh requests.
    if db.get_bind().dialect.name == "postgresql" and not db.scalar(
        text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": REFRESH_LOCK}
    ):
        return "busy", None
    state, _ = _read_active(db)
    next_attempt = _next_attempt(state, cfg)
    if not force and next_attempt is not None and datetime.now(UTC) < next_attempt:
        return "skipped", state
    return None, state


def _save_refresh(db: Session, state: SageMakerRefreshState | None, attempted: datetime,
                  result: DemandResults | None, verification: str | None, error: str | None) -> str:
    if state is None:
        state = SageMakerRefreshState(id=1)
        db.add(state)
    state.last_attempt_at = attempted
    state.last_error = error
    action = "failed"
    if result is not None:
        payload = result.model_dump(mode="json")
        payload["branches"].sort(key=lambda branch: branch["id_sede"])
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        digest = hashlib.sha256(canonical).hexdigest()
        snapshot = db.scalar(select(SageMakerSnapshot).where(SageMakerSnapshot.digest == digest))
        now = datetime.now(UTC)
        if snapshot is None:
            snapshot = SageMakerSnapshot(id=uuid.uuid4(), digest=digest, payload=payload, created_at=now)
            db.add(snapshot)
            db.flush()  # Flush the referenced snapshot before updating the refresh pointer.
        action = "unchanged" if state.snapshot_id == snapshot.id else "updated"
        state.snapshot_id = snapshot.id
        state.last_success_at = now
        state.verification = verification
    db.commit()
    return action


async def refresh(db: Session, *, force: bool = True, client: httpx.AsyncClient | None = None,
                  cfg: Settings = settings) -> dict:
    """Refresh with a dedicated DB session (commits the new snapshot and status atomically)."""
    try:
        action = "disabled"
        if cfg.sagemaker_results_enabled:
            action, state = await run_in_threadpool(_prepare_refresh, db, force, cfg)
            if action is None:
                attempted = datetime.now(UTC)
                result = verification = error = None
                try:
                    if client is not None:
                        result, verification = await fetch_results(client, cfg)
                    else:
                        async with httpx.AsyncClient(trust_env=False) as http_client:
                            result, verification = await fetch_results(http_client, cfg)
                except ResultsError as exc:
                    error = str(exc)
                    logger.warning("SageMaker results refresh failed: %s", error)
                action = await run_in_threadpool(_save_refresh, db, state, attempted, result, verification, error)
        return {**await run_in_threadpool(read_status, db, cfg), "refresh": action}
    finally:
        await run_in_threadpool(db.rollback)


async def refresh_loop() -> None:
    """Run immediately if due; sleep until TTL/retry; propagate cancellation on shutdown."""
    while settings.sagemaker_results_enabled:
        delay = settings.sagemaker_results_retry_seconds
        try:
            with SessionLocal() as db:
                status = await refresh(db, force=False)
            next_attempt = status["next_refresh_at"]
            if next_attempt is not None and status["refresh"] != "busy":
                delay = max(1, (next_attempt - datetime.now(UTC)).total_seconds())
        except SQLAlchemyError as exc:
            logger.warning("SageMaker results database error: %s", type(exc).__name__)
        await asyncio.sleep(delay)
