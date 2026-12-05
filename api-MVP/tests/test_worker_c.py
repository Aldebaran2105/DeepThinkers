import json

import pytest

from app.integrations.sagemaker import SageMakerRuntime
from app.modules.optimization.service import optimize_staffing
from scripts.backtest_economics import scenarios


def test_sagemaker_missing_endpoint_is_unavailable(monkeypatch):
    from app.integrations import sagemaker

    monkeypatch.setattr(sagemaker.settings, "sagemaker_endpoint_name", "")
    assert SageMakerRuntime(client=object()).invoke({"target": "monthly_credit"}) is None


def test_sagemaker_monthly_credit_response_contract(monkeypatch):
    from app.integrations import sagemaker

    class Body:
        def read(self):
            return json.dumps({"monthly_credit_probability": 0.2,
                               "monthly_credit_count_estimate": 3}).encode()

    class Client:
        def invoke_endpoint(self, **kwargs):
            assert "competition" not in kwargs["Body"]
            return {"Body": Body()}

    monkeypatch.setattr(sagemaker.settings, "sagemaker_endpoint_name", "endpoint")
    result = SageMakerRuntime(client=Client()).invoke(
        {"target": "monthly_credit_probability_and_count"}
    )
    assert result["monthly_credit_count_estimate"] == 3


def test_staffing_optimizer_obeys_origin_floor_and_transfer_support():
    result = optimize_staffing(scenarios()[0])
    assert result["status"] == "proposed"
    assert result["requires_human_approval"]
    assert result["optimized"]["staff_by_branch"]["north"] >= 2
    assert result["optimized"]["transfer_cost"] <= 40
    assert result["baseline_no_transfer"]["transfer_cost"] == 0


def test_travel_delay_blocks_transfer_and_minimum_demand_can_be_infeasible():
    case = scenarios()[0]
    case["transfers"][0]["travel_minutes"] = 61
    case["minimum_total_served"] = 60
    assert optimize_staffing(case)["status"] == "infeasible"


def test_infeasible_economics_fixture_is_marked():
    assert optimize_staffing(scenarios()[1])["status"] == "infeasible"


def test_invalid_staff_floor_rejected():
    with pytest.raises(ValueError, match="min_staff"):
        optimize_staffing({"branches": [{"id": "x", "available_staff": 0, "min_staff": 1,
                                          "demand": 0, "capacity": 0}]})


def test_optimizer_does_not_transfer_when_target_demand_is_already_met():
    result = optimize_staffing({
        "branches": [
            {"id": "origin", "available_staff": 2, "min_staff": 1, "demand": 0, "capacity": 20},
            {"id": "target", "available_staff": 1, "min_staff": 0, "demand": 10, "capacity": 20},
        ],
        "transfers": [{"origin": "origin", "target": "target", "max_staff": 1,
                       "travel_minutes": 5, "cost": 1}],
        "units_per_staff": 10, "horizon_minutes": 30, "budget": 10,
        "value_per_served_unit": 5,
    })
    assert result["transfers"] == []
    assert result["simulated_net_value"] == 0


def test_optimizer_values_only_partial_incremental_served_demand():
    result = optimize_staffing({
        "branches": [
            {"id": "origin", "available_staff": 2, "min_staff": 1, "demand": 10, "capacity": 20},
            {"id": "target", "available_staff": 1, "min_staff": 0, "demand": 15, "capacity": 100},
        ],
        "transfers": [{"origin": "origin", "target": "target", "max_staff": 1,
                       "travel_minutes": 5, "cost": 4}],
        "units_per_staff": 10, "horizon_minutes": 30, "budget": 10,
        "value_per_served_unit": 1,
    })
    assert result["transfers"][0]["staff"] == 1
    assert result["optimized"]["served_demand"] - result["baseline_no_transfer"]["served_demand"] == 5
    assert result["simulated_net_value"] == 1


def test_optimizer_never_recommends_transfer_beyond_horizon():
    result = optimize_staffing({
        "branches": [
            {"id": "origin", "available_staff": 2, "min_staff": 1, "demand": 10, "capacity": 20},
            {"id": "target", "available_staff": 0, "min_staff": 0, "demand": 10, "capacity": 20},
        ],
        "transfers": [{"origin": "origin", "target": "target", "max_staff": 1,
                       "travel_minutes": 31, "cost": 0}],
        "units_per_staff": 10, "horizon_minutes": 30, "budget": 10,
        "value_per_served_unit": 5,
    })
    assert result["transfers"] == []
