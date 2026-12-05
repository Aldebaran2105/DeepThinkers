from collections import defaultdict
from datetime import UTC, datetime, timedelta
import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.dependencies import current_user
from app.database.postgres import get_db
from app.modules.analytics.credit import credit_projection
from app.modules.models import (Branch, BranchStatus, OccupancyEstimate, Recommendation,
                                TelemetryEvent, User)

router = APIRouter(tags=["analytics"])


def unavailable(metric: str, unit: str, assumptions: list[str] | None = None) -> dict:
    return {
        "available": False,
        "status": "unavailable",
        "value": None,
        "unit": unit,
        "time": None,
        "provenance": {"source": "unavailable", "metric": metric},
        "assumptions": assumptions or [],
    }


def _metric(value, unit: str, source: str, at: str | None, assumptions: list[str] | None = None) -> dict:
    return {"available": value is not None, "status": "available" if value is not None else "unavailable",
            "value": value, "unit": unit, "time": at,
            "provenance": {"source": source}, "assumptions": assumptions or []}


def _latest_by_branch(db: Session, model, branch_id_column, *, where=()) -> dict:
    branch_column = getattr(model, branch_id_column)
    ranked = select(
        model.id.label("row_id"),
        func.row_number().over(
            partition_by=branch_column,
            order_by=(model.observed_at.desc(), model.id.desc()),
        ).label("row_number"),
    ).where(*where).subquery()
    rows = db.scalars(select(model).join(ranked, model.id == ranked.c.row_id)
                      .where(ranked.c.row_number == 1))
    return {getattr(row, branch_id_column): row for row in rows}


def _provenance(values: list[bool], *, synthetic_source: str, observed_source: str) -> str:
    if values and all(values):
        return synthetic_source
    if any(values):
        return "mixed"
    return observed_source


def _simulated_savings(db: Session) -> dict:
    recommendation = db.scalar(select(Recommendation).where(
        Recommendation.kind == "synthetic_staff_reallocation",
        Recommendation.status == "proposed").order_by(Recommendation.created_at.desc()))
    if not recommendation:
        return unavailable("simulated_cost_proxy_difference", "PEN",
                           ["No proposed simulated optimization run is stored."])
    content = recommendation.content or {}
    result = content.get("result", {})
    baseline = result.get("baseline_no_transfer") or result.get("baseline")
    optimized = result.get("optimized")
    provenance = content.get("provenance", {})
    value_per_unit = provenance.get("value_per_served_unit")
    if not baseline or not optimized or value_per_unit is None:
        return unavailable("simulated_cost_proxy_difference", "PEN",
                           ["Recommendation lacks comparable cost assumptions."])
    value_per_unit = float(value_per_unit)
    baseline_cost = float(baseline.get("unserved_demand", 0)) * value_per_unit
    optimized_cost = (float(optimized.get("unserved_demand", 0)) * value_per_unit
                      + float(optimized.get("transfer_cost", 0)))
    delta = baseline_cost - optimized_cost
    return {"available": True, "status": "simulated", "source": "MOCK", "unit": "PEN",
            "value": delta, "potential_cost_reduction": delta,
            "baseline_cost_proxy": baseline_cost, "optimized_cost_proxy": optimized_cost,
            "cost_of_idle_capacity": None, "unserved_opportunity_penalty": value_per_unit,
            "transfer_cost": float(optimized.get("transfer_cost", 0)),
            "time": recommendation.created_at,
            "provenance": {"source": "MOCK_OR_TOOLS", "recommendation_id": str(recommendation.id)},
            "assumptions": ["Synthetic unserved-unit penalty; not observed revenue, profit, or bank savings.",
                "Baseline and optimized scenarios use the same demand and penalty.",
                "Excludes idle-capacity cost and any unconfigured costs."],
            "requires_human_approval": True, "realized": False}


@router.get("/dashboard/summary")
def dashboard(_: User = Depends(current_user), db: Session = Depends(get_db)):
    branches = list(db.scalars(select(Branch)))
    statuses = list(db.scalars(select(BranchStatus)))
    by_id = {status.branch_id: status for status in statuses}
    simulated_count = sum(branch.is_simulated for branch in branches)
    now_dt = datetime.now(UTC)
    now = now_dt.isoformat()
    latest_queues = _latest_by_branch(db, TelemetryEvent, "branch_id",
                                     where=(TelemetryEvent.source == "wavetec",))
    latest_estimates = _latest_by_branch(db, OccupancyEstimate, "branch_id")
    known_status = [by_id[b.id] for b in branches if b.id in by_id]
    occupancy_values = [s.physical_occupancy for s in known_status if s.physical_occupancy is not None]
    staff_values = [s.staff_present for s in known_status if s.staff_present is not None]
    waiting_values = [row.payload.get("waiting_tickets") for row in latest_queues.values()
                      if row.payload.get("waiting_tickets") is not None]
    waits = [row.payload.get("average_wait_seconds") for row in latest_queues.values()
             if row.payload.get("average_wait_seconds") is not None]
    estimates_by_branch = latest_estimates
    kalman_values = [float(estimate.state["physical"])
                     for estimate in estimates_by_branch.values()
                     if estimate.state.get("physical") is not None]
    kalman_occupancy = sum(kalman_values) if kalman_values else None
    kalman_source = _provenance(
        [bool(estimate.state.get("synthetic", False)) for estimate in estimates_by_branch.values()],
        synthetic_source="MOCK_KALMAN", observed_source="kalman",
    )
    healthy = sum(estimates_by_branch.get(b.id) is not None
                  and estimates_by_branch[b.id].state.get("health") == "HEALTHY" for b in branches)
    alerts = sum((by_id.get(b.id) is not None and by_id[b.id].operational_state == "saturated")
                 or (estimates_by_branch.get(b.id) is not None
                     and estimates_by_branch[b.id].state.get("health") in {"OFFLINE", "DEGRADED"})
                 for b in branches)
    age_values = [(now_dt - s.updated_at.replace(tzinfo=UTC)
                   if s.updated_at.tzinfo is None else now_dt - s.updated_at).total_seconds()
                  for s in known_status]
    savings = _simulated_savings(db)
    active_recommendations = db.scalar(select(func.count()).select_from(Recommendation).where(
        Recommendation.status == "proposed")) or 0
    occupancy_source = _provenance(
        [status.data_source in {"simulated", "MOCK"} for status in known_status],
        synthetic_source="MOCK", observed_source="branch_status",
    )
    queue_synthetic = [row.is_simulated for row in latest_queues.values()]
    queue_source = _provenance(queue_synthetic, synthetic_source="MOCK_WAVETEC",
                               observed_source="WAVETEC")
    assumptions = ["MOCK values are simulations, not measurements or YOLO inference.",
                   "Ticket counts come from Wavetec-like telemetry; they differ from people occupancy."]
    credit = credit_projection(db)
    return {
        # Legacy fields retained for existing clients.
        "branch_count": len(branches),
        "simulated_branch_count": simulated_count,
        "saturated_count": sum(
            by_id.get(branch.id) is not None
            and by_id[branch.id].operational_state == "saturated"
            for branch in branches
        ),
        "available_count": sum(
            by_id.get(branch.id) is not None
            and by_id[branch.id].operational_state == "available"
            for branch in branches
        ),
        "credit_opportunity_total": credit["value"],
        "credit_opportunity": credit,
        "savings": {
            **savings,
            "message": "Scenario cost proxy only; not realized savings." if savings.get("status") == "simulated"
                       else "No comparable optimization scenario is available.",
        },
        "source": "simulated" if simulated_count else "branch_registry",
        "status": "available" if branches else "unavailable",
        "time": now,
        "provenance": {"source": "branch_registry", "simulated_branch_count": simulated_count},
        "assumptions": assumptions,
        "total_branches": len(branches),
        "healthy_branches": healthy,
        "alert_branches": alerts,
        "saturated_branches": sum(by_id.get(b.id) is not None
                                  and by_id[b.id].operational_state == "saturated" for b in branches),
        "physical_occupancy_people": sum(occupancy_values) if occupancy_values else None,
        "kalman_estimated_occupancy_people": kalman_occupancy,
        "pending_tickets": sum(waiting_values) if waiting_values else None,
        "average_wait_seconds": sum(waits) / len(waits) if waits else None,
        "available_advisors": sum(staff_values) if staff_values else None,
        "active_recommendations": active_recommendations,
        "data_age_seconds": max(age_values) if age_values else None,
        "sensor_health": {str(branch): estimate.state.get("health", "unavailable")
                          for branch, estimate in estimates_by_branch.items()},
        "metrics": {
            "registered_branches": {
                "available": bool(branches),
                "status": "available" if branches else "unavailable",
                "value": len(branches) if branches else None,
                "unit": "branches",
                "time": now,
                "provenance": {"source": "branch_registry"},
                "assumptions": [],
            },
            "opportunity": _metric(credit["value"], "expected_disbursement_customers",
                                   credit["source"], credit.get("as_of"),
                                   ["Historical projection. Branch assignment is simulated."])
                           if credit["available"] else unavailable("opportunity", "score"),
            "occupancy": _metric(kalman_occupancy, "people", kalman_source, now, assumptions),
            "pending_tickets": _metric(sum(waiting_values) if waiting_values else None, "tickets",
                                         queue_source, now, assumptions),
            "available_advisors": _metric(sum(staff_values) if staff_values else None, "advisors",
                                           occupancy_source, now, assumptions),
            "average_wait": _metric(sum(waits) / len(waits) if waits else None, "seconds",
                                      queue_source, now, assumptions),
            "savings": savings,
        },
    }


@router.get("/analytics/occupancy")
def occupancy(_: User = Depends(current_user), db: Session = Depends(get_db),
              branch_id: UUID | None = None,
              from_time: datetime | None = Query(default=None, alias="from"),
              to_time: datetime | None = Query(default=None, alias="to"),
              granularity: Literal["raw", "minute", "hour", "day"] = "raw"):
    query = select(OccupancyEstimate)
    if branch_id:
        query = query.where(OccupancyEstimate.branch_id == branch_id)
    if from_time:
        query = query.where(OccupancyEstimate.observed_at >= from_time)
    if to_time:
        query = query.where(OccupancyEstimate.observed_at <= to_time)
    rows = list(db.scalars(query.order_by(OccupancyEstimate.observed_at.desc()).limit(5000)))
    if not rows:
        return unavailable("occupancy", "people", ["No stored occupancy estimates."])
    rows.reverse()
    if granularity != "raw":
        buckets = defaultdict(list)
        for row in rows:
            timestamp = row.observed_at
            if granularity == "minute":
                bucket = timestamp.replace(second=0, microsecond=0)
            elif granularity == "hour":
                bucket = timestamp.replace(minute=0, second=0, microsecond=0)
            else:
                bucket = timestamp.replace(hour=0, minute=0, second=0, microsecond=0)
            buckets[(row.branch_id, bucket)].append(row)
        series = []
        for (branch, bucket), samples in sorted(buckets.items(), key=lambda item: item[0][1]):
            state = {key: sum(float(sample.state.get(key, 0)) for sample in samples) / len(samples)
                     for key in ("physical", "waiting", "serving")}
            latest = samples[-1]
            series.append({"branch_id": str(branch), "time": bucket, "state": state,
                "sample_count": len(samples), "warmup": latest.warmup,
                "health": latest.state.get("health"), "sensor_state": latest.state.get("sensor_state")})
    else:
        series = [{"branch_id": str(row.branch_id), "time": row.observed_at,
                   "state": row.state, "uncertainty": row.uncertainty, "warmup": row.warmup,
                   "health": row.state.get("health"), "sensor_state": row.state.get("sensor_state")}
                  for row in rows]
    synthetic = all(row.state.get("synthetic", False) for row in rows)
    estimate_source = _provenance([bool(row.state.get("synthetic", False)) for row in rows],
                                  synthetic_source="MOCK_KALMAN", observed_source="kalman")
    return {"available": True, "status": "available", "unit": "people",
            "source": estimate_source, "synthetic": synthetic,
            "series": series,
            "assumptions": ["Synthetic simulator output; MOCK is not model inference or real occupancy."]}


@router.get("/analytics/queues")
def queues(_: User = Depends(current_user), db: Session = Depends(get_db),
           branch_id: UUID | None = None,
           from_time: datetime | None = Query(default=None, alias="from"),
           to_time: datetime | None = Query(default=None, alias="to"),
           limit: int = Query(default=500, ge=1, le=5000)):
    query = select(TelemetryEvent).where(TelemetryEvent.source == "wavetec")
    if branch_id:
        query = query.where(TelemetryEvent.branch_id == branch_id)
    if from_time:
        query = query.where(TelemetryEvent.observed_at >= from_time)
    if to_time:
        query = query.where(TelemetryEvent.observed_at <= to_time)
    rows = list(db.scalars(query.order_by(TelemetryEvent.observed_at.desc()).limit(limit)))
    if not rows:
        return unavailable("queue_operations", "tickets", ["No Wavetec telemetry stored."])
    rows.reverse()
    queue_source = _provenance([row.is_simulated for row in rows],
                               synthetic_source="MOCK_WAVETEC", observed_source="WAVETEC")
    return {"available": True, "status": "available", "source": queue_source, "unit": "tickets",
            "synthetic": all(row.is_simulated for row in rows),
            "series": [{"branch_id": str(row.branch_id), "time": row.observed_at,
                "payload": row.payload, "source_mode": row.source_mode,
                "synthetic": row.is_simulated} for row in rows],
            "assumptions": ["MOCK Wavetec-like operational observations; not a vendor connection."]}


@router.get("/analytics/opportunity")
def opportunity(_: User = Depends(current_user), db: Session = Depends(get_db)):
    credit = credit_projection(db)
    if not credit["available"]:
        return {**unavailable("opportunity", "score"), "branches": []}
    return credit


@router.get("/analytics/savings")
def savings(_: User = Depends(current_user)):
    return {
        **unavailable("realized_savings", "currency"),
        "message": "No realized savings measurement is configured; simulations are not savings.",
    }


@router.get("/analytics/privacy")
def privacy(_: User = Depends(current_user), db: Session = Depends(get_db)):
    since = datetime.now(UTC) - timedelta(hours=24)
    rows = list(db.scalars(select(TelemetryEvent).where(
        TelemetryEvent.source == "yolo", TelemetryEvent.observed_at >= since)))
    if not rows:
        return unavailable("privacy_metrics", "not_applicable", ["No YOLO telemetry in the last 24 hours."])
    payload_bytes = sum(len(json.dumps(row.payload, separators=(",", ":"), ensure_ascii=False).encode())
                        for row in rows)
    latency = [row.processing_latency_ms for row in rows if row.processing_latency_ms is not None]
    latest_estimates = list(db.scalars(select(OccupancyEstimate).order_by(
        OccupancyEstimate.observed_at.desc()).limit(500)))
    latest_by_branch = {}
    for row in latest_estimates:
        latest_by_branch.setdefault(row.branch_id, row)
    return {"available": True, "status": "available", "source": "telemetry_ledger",
            "synthetic": all(row.is_simulated for row in rows),
            "period_hours": 24, "telemetry_events_persisted": len(rows),
            "frames_processed": sum(int(row.frames_processed or 0) for row in rows),
            "frames_discarded": sum(int(row.frames_discarded or 0) for row in rows),
            "serialized_payload_json_bytes": payload_bytes,
            "mean_processing_latency_ms": sum(latency) / len(latency) if latency else None,
            "operational_images_persisted": 0, "operational_images_sent": 0,
            "image_metrics_provenance": "API/edge design: telemetry contract contains aggregate numbers only",
            "sensor_status": [{"branch_id": str(branch_id),
                "health": estimate.state.get("health", "unavailable"),
                "updated_at": estimate.observed_at}
                for branch_id, estimate in latest_by_branch.items()],
            "assumptions": ["Payload bytes serialize JSON fields only; not measured HTTP wire bytes.",
                "Zero image counts describe this aggregate-only API contract, not a forensic storage audit.",
                "MOCK frame counts are simulated, not observed camera activity."]}


@router.get("/analytics/model-performance")
def model_performance(_: User = Depends(current_user)):
    return unavailable("model_performance", "metric_value", ["No deployed model evaluation artifact is configured."])
