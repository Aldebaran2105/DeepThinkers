"""Shared scenario math; published potential is not observed traffic or booked credit."""

from math import floor, isfinite

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.models import Branch, BranchStatus, OccupancyEstimate


class CommercialAssumptions(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    capture_rate: float = Field(default=0.25, ge=0, le=1)
    in_person_share: float = Field(default=0.5, ge=0, le=1)
    visits_per_in_person_capture: float = Field(default=1.25, ge=0, le=10)
    operating_days: int = Field(default=22, ge=1, le=31)
    operating_minutes_per_day: int = Field(default=480, ge=1, le=1440)
    horizon_minutes: int = Field(default=480, ge=1, le=1440)
    minutes_per_visit: float = Field(default=20, ge=1, le=480)

    @model_validator(mode="after")
    def within_operating_day(self):
        if self.horizon_minutes > self.operating_minutes_per_day:
            raise ValueError("horizon_minutes cannot exceed operating_minutes_per_day")
        return self


def nonnegative_number(value) -> float | None:
    if type(value) not in (int, float):
        return None
    try:
        return float(value) if value >= 0 and isfinite(value) else None
    except OverflowError:
        return None


def calculate_commercial_load(
    expected_credits: float,
    assumptions: CommercialAssumptions | None = None,
    *,
    staff_present: int | None = None,
    pending_customers: int | None = None,
    physical_capacity: int | None = None,
    occupancy_people: float | None = None,
) -> dict:
    """Convert the historical monthly opportunity using explicit, synthetic assumptions."""
    a = assumptions or CommercialAssumptions()
    credits = nonnegative_number(expected_credits)
    if credits is None:
        raise ValueError("expected_credits must be a finite, nonnegative number")
    captures = credits * a.capture_rate
    monthly_visits = captures * a.in_person_share * a.visits_per_in_person_capture
    if not isfinite(monthly_visits):
        raise ValueError("modeled monthly visits overflow")
    visits = monthly_visits / a.operating_days * (a.horizon_minutes / a.operating_minutes_per_day)
    units = floor(a.horizon_minutes / a.minutes_per_visit)
    # People present consume space, not tickets. This deliberately conservative proxy
    # holds background occupancy fixed and converts spare slots into visits via turnover.
    headroom = (max(0.0, physical_capacity - occupancy_people)
                if physical_capacity is not None and occupancy_people is not None else None)
    physical_visit_capacity = floor(headroom) * units if headroom is not None else None
    service_capacity = staff_present * units if staff_present is not None else None
    load = visits + pending_customers if pending_customers is not None else None
    capacity = (min(service_capacity, pending_customers + physical_visit_capacity)
                if service_capacity is not None and pending_customers is not None
                and physical_visit_capacity is not None else None)
    gap = max(0.0, load - capacity) if load is not None and capacity is not None else None
    return {
        "expected_credits": credits,
        "modeled_captures_month": captures,
        "modeled_in_person_visits_month": monthly_visits,
        "expected_visits_horizon": visits,
        "pending_customers": pending_customers,
        "total_workload_visits": load,
        "staff_present": staff_present,
        "units_per_staff": units,
        "service_capacity_visits": service_capacity,
        "physical_capacity_people": physical_capacity,
        "occupancy_people": occupancy_people,
        "occupancy_headroom_people": headroom,
        "additional_physical_capacity_visits": physical_visit_capacity,
        "effective_capacity_visits": capacity,
        "gap_visits": gap,
        "priority": ("unavailable" if gap is None else "high" if gap > 0 else "low"),
    }


def latest_occupancy_estimates(db: Session, branch_ids: list) -> dict:
    """Latest sample per matched branch, with stable ordering for timestamp ties."""
    ranked = select(OccupancyEstimate.id, func.row_number().over(
        partition_by=OccupancyEstimate.branch_id,
        order_by=(OccupancyEstimate.observed_at.desc(), OccupancyEstimate.id.desc()),
    ).label("rank")).where(OccupancyEstimate.branch_id.in_(branch_ids)).subquery()
    return {row.branch_id: row for row in db.scalars(select(OccupancyEstimate).join(
        ranked, OccupancyEstimate.id == ranked.c.id).where(ranked.c.rank == 1))}


def branch_load(
    expected_credits: float, branch: Branch, status: BranchStatus | None,
    estimate: OccupancyEstimate | None, assumptions: CommercialAssumptions | None = None,
) -> dict:
    """Shared dashboard/graph adapter; status and Kalman are scenario inputs, not Oct-2025 facts."""
    state = estimate.state if estimate else {}
    occupancy = (nonnegative_number(state.get("physical")) if estimate and not estimate.warmup
                 and state.get("health") not in {"OFFLINE", "DEGRADED", "WARMING_UP"}
                 else None)
    if occupancy is not None:
        source = "occupancy_estimate"
    else:
        occupancy = nonnegative_number(status.physical_occupancy) if status else None
        source = "branch_status" if occupancy is not None else "unavailable"
    pending = None
    if status and status.waiting_customers is not None and status.waiting_customers >= 0:
        # A missing count in service is not invented. Only known waiting tickets seed the queue.
        pending = status.waiting_customers + max(0, status.customers_in_service or 0)
    staff = status.staff_present if status and status.staff_present is not None else None
    return {
        **calculate_commercial_load(
            expected_credits, assumptions, staff_present=staff if staff is not None and staff >= 0 else None,
            pending_customers=pending, physical_capacity=branch.capacity if branch.capacity >= 0 else None,
            occupancy_people=occupancy,
        ),
        "occupancy_source": source,
        "occupancy_observed_at": (estimate.observed_at if source == "occupancy_estimate"
                                  else status.updated_at if source == "branch_status" else None),
        "occupancy_synthetic": (bool(state.get("synthetic")) if source == "occupancy_estimate"
                                else status.data_source.lower() in {"simulated", "mock"}
                                if source == "branch_status" else None),
        "status_source": status.data_source if status else "unavailable",
        "status_updated_at": status.updated_at if status else None,
    }
