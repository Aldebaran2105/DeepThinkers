import json
from typing import Any

import boto3

from app.core.config import settings


class SageMakerRuntime:
    def __init__(self, client: Any | None = None):
        self.client = client or boto3.client("sagemaker-runtime", region_name=settings.aws_region)

    def invoke(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        """Invoke the monthly credit forecast endpoint; return None when not configured.

        Callers may send branch-month aggregate operational features only. Competition,
        leaderboard, participant, or individual customer data is never part of this contract.
        Expected response: probability of at least one monthly credit and expected monthly
        credit count, not branch visits or footfall.
        """
        if not settings.sagemaker_endpoint_name:
            return None
        allowed = {"branch_id", "horizon_minutes", "target", "monthly_features"}
        if set(payload) - allowed:
            raise ValueError("Only aggregate monthly operational features may be sent to SageMaker")
        if payload.get("target") != "monthly_credit_probability_and_count":
            raise ValueError("SageMaker target must be monthly credit probability and count")
        response = self.client.invoke_endpoint(EndpointName=settings.sagemaker_endpoint_name,
                                               ContentType="application/json", Body=json.dumps(payload))
        result = json.loads(response["Body"].read())
        if not isinstance(result, dict) or not {
            "monthly_credit_probability", "monthly_credit_count_estimate"
        }.issubset(result):
            raise ValueError("SageMaker response must contain monthly credit probability and count")
        return result
