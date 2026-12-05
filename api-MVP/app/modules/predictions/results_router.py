from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.dependencies import current_user, require_roles
from app.database.postgres import get_db
from app.modules.models import Role
from app.modules.predictions.results import read_demand, read_status, refresh

router = APIRouter(prefix="/predictions", tags=["predictions"])


@router.get("/demand", dependencies=[Depends(current_user)])
def demand(db: Session = Depends(get_db)):
    return read_demand(db)


@router.get("/demand/{branch_id}", dependencies=[Depends(current_user)])
def branch_demand(branch_id: UUID, db: Session = Depends(get_db)):
    data = read_demand(db)
    if data["snapshot_id"] is not None:
        data["branches"] = [branch for branch in data["branches"] if branch["branch_id"] == str(branch_id)]
        if not data["branches"]:
            raise HTTPException(404, "No verified forecast mapping for this branch")
    return data


@router.get("/status", dependencies=[Depends(current_user)])
def status(db: Session = Depends(get_db)):
    return read_status(db)


@router.post("/refresh", dependencies=[Depends(require_roles(Role.ADMIN))])
async def refresh_demand(db: Session = Depends(get_db)):
    return await refresh(db)
