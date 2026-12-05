from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import current_user
from app.core.security import (digest_refresh_token, hash_password, issue_access_token,
                               new_refresh_token, verify_password)
from app.database.postgres import get_db
from app.modules.models import AuditLog, RefreshToken, User
from app.modules.auth.schemas import ChangePasswordRequest, LoginRequest, TokenResponse, UserRead

router = APIRouter(prefix="/auth", tags=["auth"])
COOKIE = "oportunia_refresh"


def require_allowed_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if not origin or "*" in settings.cors_origins or origin not in settings.cors_origins:
        raise HTTPException(403, "Request origin is not allowed")


def set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(COOKIE, token, httponly=True, secure=settings.cookie_secure,
                        samesite=settings.cookie_samesite, path="/api/v1/auth", max_age=settings.refresh_token_days * 86400)


def create_session(db: Session, user: User) -> tuple[str, str]:
    raw, digest, expiry = new_refresh_token()
    db.add(RefreshToken(user_id=user.id, token_hash=digest, expires_at=expiry))
    return issue_access_token(user.id, user.role.value), raw


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    # Edge rate limiting is configured in Nginx; production should also rate-limit at the trusted ingress.
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    access, refresh = create_session(db, user)
    db.add(AuditLog(actor_id=user.id, action="auth.login", resource_type="user", resource_id=str(user.id)))
    db.commit()
    set_refresh_cookie(response, refresh)
    return TokenResponse(access_token=access, expires_in=settings.access_token_minutes * 60)


@router.post("/refresh", response_model=TokenResponse)
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    require_allowed_origin(request)
    raw = request.cookies.get(COOKIE)
    if not raw:
        raise HTTPException(401, "Refresh cookie required")
    token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == digest_refresh_token(raw)).with_for_update())
    now = datetime.now(UTC)
    if not token:
        response.delete_cookie(COOKIE, path="/api/v1/auth")
        raise HTTPException(401, "Refresh token expired or revoked")
    if token.revoked_at:
        # Reuse of a rotated credential indicates theft: revoke all sessions for this account.
        db.query(RefreshToken).filter(RefreshToken.user_id == token.user_id,
                                      RefreshToken.revoked_at.is_(None)).update({RefreshToken.revoked_at: now})
        db.add(AuditLog(actor_id=token.user_id, action="auth.refresh_reuse_detected",
                        resource_type="user", resource_id=str(token.user_id)))
        db.commit()
        response.delete_cookie(COOKIE, path="/api/v1/auth")
        raise HTTPException(401, "Refresh token reuse detected; sessions revoked")
    expires_at = token.expires_at if token.expires_at.tzinfo else token.expires_at.replace(tzinfo=UTC)
    if expires_at <= now:
        response.delete_cookie(COOKIE, path="/api/v1/auth")
        raise HTTPException(401, "Refresh token expired or revoked")
    user = db.get(User, token.user_id)
    if not user or not user.is_active:
        raise HTTPException(401, "User unavailable")
    token.revoked_at = now
    access, replacement = create_session(db, user)
    db.flush()
    new_row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == digest_refresh_token(replacement)))
    token.replaced_by = new_row.id
    db.add(AuditLog(actor_id=user.id, action="auth.refresh", resource_type="user", resource_id=str(user.id)))
    db.commit()
    set_refresh_cookie(response, replacement)
    return TokenResponse(access_token=access, expires_in=settings.access_token_minutes * 60)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    require_allowed_origin(request)
    raw = request.cookies.get(COOKIE)
    if raw:
        token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == digest_refresh_token(raw)))
        if token and not token.revoked_at:
            token.revoked_at = datetime.now(UTC)
            db.add(AuditLog(actor_id=token.user_id, action="auth.logout", resource_type="user", resource_id=str(token.user_id)))
            db.commit()
    response.delete_cookie(COOKIE, path="/api/v1/auth")


@router.get("/me", response_model=UserRead)
def me(user: User = Depends(current_user)):
    return UserRead(id=str(user.id), email=user.email, full_name=user.full_name, role=user.role.value)


@router.post("/change-password", status_code=204)
def change_password(payload: ChangePasswordRequest, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    user.password_hash = hash_password(payload.new_password)
    now = datetime.now(UTC)
    db.query(RefreshToken).filter(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)).update({RefreshToken.revoked_at: now})
    db.add(AuditLog(actor_id=user.id, action="auth.password_changed", resource_type="user", resource_id=str(user.id)))
    db.commit()
