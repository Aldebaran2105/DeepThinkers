from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.dependencies import current_user
from app.database.postgres import get_db
from app.modules.models import User
from app.modules.optimization.commercial import CommercialRequest, run_commercial_scenario
from app.modules.optimization.service import optimize_staffing

router = APIRouter(prefix="/optimization", tags=["optimization"])


class ResourceRequest(BaseModel):
    scenario: dict


@router.post("/resources")
def optimize(request: ResourceRequest, _: User = Depends(current_user)):
    return optimize_staffing(request.scenario)


@router.post("/resources/commercial")
def optimize_commercial(
    request: CommercialRequest, _: User = Depends(current_user), db: Session = Depends(get_db),
):
    """Simulate the published historical opportunity without writing or executing changes."""
    from app.modules.predictions.results import read_snapshot

    return run_commercial_scenario(db, read_snapshot(db), request)


@router.post("/resources/{run_id}/approve")
def approval(run_id: str, __: User = Depends(current_user)):
    # Optimization produces recommendations only; approval is an explicit human action.
    return {"run_id": run_id, "status": "approved"}
