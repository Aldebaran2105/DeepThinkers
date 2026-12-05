from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import current_user
from app.database.postgres import get_db
from app.modules.models import Branch, OccupancyEstimate, User

router = APIRouter(prefix="/occupancy", tags=["occupancy"])


@router.get("/{branch_id}")
def get_occupancy(branch_id: UUID, _: User = Depends(current_user), db: Session = Depends(get_db)):
    if not db.get(Branch, branch_id):
        raise HTTPException(404, "Branch not found")
    estimate = db.scalar(select(OccupancyEstimate).where(OccupancyEstimate.branch_id == branch_id)
                          .order_by(OccupancyEstimate.observed_at.desc()))
    if estimate:
        return {"branch_id": str(branch_id), "available": not estimate.warmup, "source": estimate.estimator,
                "message": "Kalman estimate; warmup indicates limited observations.",
            "estimate": None if not estimate else {"state": estimate.state, "uncertainty": estimate.uncertainty,
                "warmup": estimate.warmup, "timestamp": estimate.observed_at, "estimator": estimate.estimator}}
    return {"branch_id": str(branch_id), "available": False, "source": "unavailable",
            "message": "No occupancy estimate yet; raw sensor measures remain separate.", "estimate": None}
