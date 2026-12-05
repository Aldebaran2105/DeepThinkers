from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import require_roles
from app.database.postgres import get_db
from app.modules.models import AuditLog, Role, User

router = APIRouter(tags=["audit"])


@router.get("/audit")
def audit(limit: int = 100, _: User = Depends(require_roles(Role.ADMIN)), db: Session = Depends(get_db)):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(max(limit, 1), 500)))
    return [{"id": str(row.id), "actor_id": str(row.actor_id) if row.actor_id else None,
             "action": row.action, "resource_type": row.resource_type, "resource_id": row.resource_id,
             "details": row.details, "timestamp": row.created_at} for row in rows]
