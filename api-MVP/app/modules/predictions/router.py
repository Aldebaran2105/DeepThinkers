from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.dependencies import current_user
from app.integrations.sagemaker import SageMakerRuntime
from app.modules.models import User

router = APIRouter(prefix="/predictions", tags=["predictions"])


class DemandRequest(BaseModel):
    branch_id: str
    horizon_minutes: int = Field(gt=0, le=10080)


@router.post("/demand")
def demand(request: DemandRequest, __: User = Depends(current_user)):
    result = SageMakerRuntime().invoke({
        "branch_id": request.branch_id,
        "horizon_minutes": request.horizon_minutes,
        "target": "monthly_credit_probability_and_count",
    })
    if result is None:
        return {"status": "unavailable", "source": "unavailable", "reason": "endpoint_not_configured"}
    return {"status": "available", "source": "sagemaker", **result}
