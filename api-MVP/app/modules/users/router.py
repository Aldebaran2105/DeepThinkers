from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import require_roles
from app.core.security import hash_password
from app.database.postgres import get_db
from app.modules.models import AuditLog, Role, User

router = APIRouter(prefix="/users", tags=["users"])


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=12, max_length=256)
    role: Role = Role.ANALYST


@router.get("")
def list_users(_: User = Depends(require_roles(Role.ADMIN, Role.MANAGER)), db: Session = Depends(get_db)):
    return [{"id": str(u.id), "email": u.email, "full_name": u.full_name, "role": u.role.value}
            for u in db.scalars(select(User).order_by(User.email))]


@router.post("", status_code=201)
def create_user(payload: UserCreate, actor: User = Depends(require_roles(Role.ADMIN)), db: Session = Depends(get_db)):
    email = payload.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "Email already exists")
    user = User(email=email, full_name=payload.full_name, password_hash=hash_password(payload.password), role=payload.role)
    db.add(user)
    db.flush()
    db.add(AuditLog(actor_id=actor.id, action="user.created", resource_type="user", resource_id=str(user.id)))
    db.commit()
    return {"id": str(user.id), "email": user.email, "full_name": user.full_name, "role": user.role.value}
