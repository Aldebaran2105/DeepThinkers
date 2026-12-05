from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import current_user
from app.database.postgres import get_db
from app.modules.branches.operations import BranchOperations, read_operations
from app.modules.models import Branch, BranchStatus, TelemetryEvent, User

router = APIRouter(prefix="/branches", tags=["branches"])


def branch_read(b: Branch) -> dict:
    return {"id": str(b.id), "code": b.code, "name": b.name, "address": b.address,
            "region_id": str(b.region_id), "capacity": b.capacity,
            "opportunity_score": b.opportunity_score, "source": "simulated" if b.is_simulated else "real"}


@router.get("")
def list_branches(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return [branch_read(b) for b in db.scalars(select(Branch).order_by(Branch.code))]


@router.get("/{branch_id}")
def get_branch(branch_id: UUID, _: User = Depends(current_user), db: Session = Depends(get_db)):
    branch = db.get(Branch, branch_id)
    if not branch:
        raise HTTPException(404, "Branch not found")
    return branch_read(branch)


@router.get("/{branch_id}/status")
def get_status(branch_id: UUID, _: User = Depends(current_user), db: Session = Depends(get_db)):
    if not db.get(Branch, branch_id):
        raise HTTPException(404, "Branch not found")
    row = db.get(BranchStatus, branch_id)
    return {"branch_id": str(branch_id), "status": row.operational_state if row else "unknown",
            "physical_occupancy": row.physical_occupancy if row else None,
            "waiting_customers": row.waiting_customers if row else None,
            "customers_in_service": row.customers_in_service if row else None,
            "virtual_tickets": row.virtual_tickets if row else None,
            "staff_present": row.staff_present if row else None,
            "updated_at": row.updated_at.isoformat() if row else None,
            "source": row.data_source if row else "unavailable"}


@router.get("/{branch_id}/operations")
def get_operations(branch_id: UUID, _: User = Depends(current_user),
                   db: Session = Depends(get_db)) -> BranchOperations:
    branch = db.get(Branch, branch_id)
    if not branch:
        raise HTTPException(404, "Branch not found")
    return read_operations(db, branch, settings.blb_pilot_branch_code)


@router.get("/{branch_id}/telemetry")
def telemetry(branch_id: UUID, limit: int = 100, _: User = Depends(current_user), db: Session = Depends(get_db)):
    if not db.get(Branch, branch_id):
        raise HTTPException(404, "Branch not found")
    rows = db.scalars(select(TelemetryEvent).where(TelemetryEvent.branch_id == branch_id)
                      .order_by(TelemetryEvent.observed_at.desc()).limit(min(max(limit, 1), 500)))
    return [{"id": str(r.id), "source": r.source, "timestamp": r.observed_at,
             "payload": r.payload, "quality": r.quality, "simulated": r.is_simulated} for r in rows]
