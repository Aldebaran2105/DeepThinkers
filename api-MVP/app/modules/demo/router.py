import os

from fastapi import APIRouter, Depends, HTTPException

from app.core.dependencies import current_user
from app.modules.models import User

router = APIRouter(prefix="/demo", tags=["demo"], dependencies=[Depends(current_user)])

# Intentionally empty: no assets have been reviewed and approved for public demo use.
APPROVED_ASSETS: tuple[str, ...] = ()


def require_demo_mode() -> None:
    if os.getenv("DEMO_MODE", "false").strip().lower() not in {"1", "true", "yes", "on"}:
        raise HTTPException(status_code=404, detail="Demo is disabled")


@router.get("/status")
def demo_status(_: User = Depends(current_user)):
    require_demo_mode()
    return {
        "available": True,
        "status": "limited",
        "source": "demo",
        "assets": [],
        "message": "Demo mode is enabled; no approved assets are configured.",
    }


@router.get("/assets")
def demo_assets(_: User = Depends(current_user)):
    require_demo_mode()
    return {"available": bool(APPROVED_ASSETS), "source": "approved_demo_assets", "assets": list(APPROVED_ASSETS)}
