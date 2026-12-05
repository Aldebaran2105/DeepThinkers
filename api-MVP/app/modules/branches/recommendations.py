from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import current_user
from app.database.postgres import get_db
from app.modules.models import Recommendation, User

router = APIRouter(tags=["recommendations"])


@router.get("/recommendations")
def recommendations(_: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Recommendation).order_by(Recommendation.created_at.desc()).limit(100))
    return [{"id": str(row.id), "branch_id": str(row.branch_id) if row.branch_id else None,
             "kind": row.kind, "content": row.content, "status": row.status,
             "created_at": row.created_at, "source": "simulated"} for row in rows]
