"""Read-only historical scenario derived from SageMaker's published aggregate."""

from math import ceil
from uuid import UUID

from neo4j import READ_ACCESS, Query
from neo4j.exceptions import DriverError, Neo4jError
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.neo4j import driver
from app.modules.models import Branch, BranchStatus, BranchSupport
from app.modules.optimization.service import optimize_staffing
from app.modules.predictions.commercial import (
    CommercialAssumptions,
    branch_load,
    latest_occupancy_estimates,
    nonnegative_number,
)
from app.modules.queues.router import QueueSimulation, simulate_transient


class CommercialRequest(CommercialAssumptions):
    min_staff_per_branch: int = Field(default=1, ge=0, le=1000)
    budget: float = Field(default=0, ge=0, le=1_000_000)
    value_per_served_visit: float = Field(default=2.5, gt=0, le=1_000_000)
    seed: int = Field(default=0, ge=0, le=2**31 - 1)


def _normalized_arc(row: dict, allowed: set[str]) -> dict | None:
    origin, target = row.get("origin"), row.get("target")
    if (not isinstance(origin, str) or not isinstance(target, str)
            or origin == target or origin not in allowed or target not in allowed):
        return None
    limit = nonnegative_number(row.get("max_staff"))
    minutes = nonnegative_number(row.get("travel_minutes"))
    cost = nonnegative_number(row.get("cost"))
    if (limit is None or not limit.is_integer() or not 0 < limit <= 10000
            or minutes is None or not minutes.is_integer() or minutes > 10000
            or cost is None or cost > 1_000_000):
        return None
    return {"origin": origin, "target": target, "max_staff": int(limit),
            "travel_minutes": int(minutes), "cost": round(cost, 2),
            "simulated": row.get("simulated")}


def _support_arcs(db: Session, ids: list[UUID]) -> tuple[list[dict], dict]:
    allowed = {str(branch_id) for branch_id in ids}
    if driver is not None:
        try:
            with driver.session(default_access_mode=READ_ACCESS) as session:
                rows = session.run(Query("""
                    MATCH (a:Branch) WHERE a.id IN $ids
                    OPTIONAL MATCH (a)-[r:CAN_SUPPORT]->(b:Branch) WHERE b.id IN $ids
                    RETURN a.id AS origin, b.id AS target,
                           r.max_transferable_staff AS max_staff,
                           r.travel_time_minutes AS travel_minutes, r.transfer_cost AS cost,
                           r.simulated AS simulated
                """, timeout=3), ids=sorted(allowed)).data()
            if {row['origin'] for row in rows} == allowed:
                return _unique_arcs(rows, allowed), {"source": "neo4j", "fallback_reason": None}
            reason = "neo4j_branch_nodes_missing"
        except (DriverError, Neo4jError, OSError):
            reason = "neo4j_unavailable"
    else:
        reason = "neo4j_not_configured"
    sql_rows = db.scalars(select(BranchSupport).where(
        BranchSupport.source_branch_id.in_(ids), BranchSupport.target_branch_id.in_(ids)))
    rows = [{"origin": str(row.source_branch_id), "target": str(row.target_branch_id),
             "max_staff": row.max_transferable_staff, "travel_minutes": row.travel_time_minutes,
             "cost": row.transfer_cost, "simulated": row.is_simulated} for row in sql_rows]
    return _unique_arcs(rows, allowed), {"source": "postgresql_fallback", "fallback_reason": reason}


def _unique_arcs(rows: list[dict], allowed: set[str]) -> list[dict]:
    arcs = [arc for row in rows if (arc := _normalized_arc(row, allowed)) is not None]
    # Duplicate edges must not multiply the transferable staff allowance for a pair.
    counts: dict[tuple[str, str], int] = {}
    for arc in arcs:
        key = arc["origin"], arc["target"]
        counts[key] = counts.get(key, 0) + 1
    return sorted((arc for arc in arcs if counts[arc["origin"], arc["target"]] == 1),
                  key=lambda arc: (arc["origin"], arc["target"]))


def _simulate_queue(load: dict, request: CommercialRequest) -> dict:
    pending = load["pending_customers"]
    modeled_arrivals = load["expected_visits_horizon"]
    staff = load["staff_present"]
    result = simulate_transient(QueueSimulation(
        arrival_rate_per_hour=modeled_arrivals * 60 / request.horizon_minutes,
        service_rate_per_hour_per_advisor=60 / request.minutes_per_visit,
        active_advisors=staff,
        pending_customers=pending,
        horizon_minutes=request.horizon_minutes,
        seed=request.seed,
        service_type="commercial_scenario",
    ))
    # Existing SimPy implementation counts the initial tickets twice in the staffed case.
    waiting = result["remaining_waiting"] - (pending if staff else 0)
    return {"served": result["served"], "remaining_waiting": waiting,
            "mean_wait_minutes": result["mean_wait_minutes"]}


def run_commercial_scenario(db: Session, snapshot: dict | None, request: CommercialRequest) -> dict:
    response = {
        "status": "unavailable", "mode": "historical_simulation", "synthetic": True,
        "executed": False, "requires_human_approval": True,
        "assumptions": request.model_dump(), "branches": [], "excluded_branches": [],
        "support_graph": None, "optimization": None,
    }
    if snapshot is None:
        return {**response, "reason": "published_snapshot_unavailable", "snapshot": None}
    response["snapshot"] = {
        "snapshot_id": snapshot.get("snapshot_id"), "source": "sagemaker_processing",
        "as_of": snapshot.get("as_of"), "model_version": snapshot.get("model_version"),
        "prediction_month": snapshot.get("prediction_month"), "assignment": snapshot.get("assignment"),
    }
    response["limitations"] = {
        "operational_inputs": "latest operational inputs; not observations from the projection month",
        "arrivals": "uniform modeled commercial visits; not measured arrivals or a current forecast",
        "simpy": "baseline stochastic queue; excludes virtual tickets and physical admission limits",
        "ortools": "integer visits rounded up per branch; transfers accrue full staff capacity if timely",
        "value": "synthetic planning value per served visit, not credit revenue or realized savings",
    }
    mapped: dict[UUID, dict] = {}
    duplicates: set[UUID] = set()
    for row in snapshot.get("branches", []):
        try:
            branch_id = UUID(row.get("branch_id") or "")
        except ValueError:
            response["excluded_branches"].append({
                "id_sede": row.get("id_sede"),
                "reason": "branch_unmapped",
            })
            continue
        if branch_id in mapped:
            duplicates.add(branch_id)
        mapped[branch_id] = row
    ids = sorted(mapped)
    if not ids:
        return {**response, "reason": "no_matched_branches"}
    branches = {row.id: row for row in db.scalars(select(Branch).where(Branch.id.in_(ids)))}
    statuses = {row.branch_id: row for row in db.scalars(select(BranchStatus).where(
        BranchStatus.branch_id.in_(ids)))}
    estimates = latest_occupancy_estimates(db, ids)

    solver_branches = []
    total_load = 0
    for branch_id in ids:
        branch = branches.get(branch_id)
        row = mapped[branch_id]
        # Read only per-branch potential; the portfolio expected_count is never allocated here.
        credits = nonnegative_number(row.get("total_estimado"))
        exclusion = {"branch_id": str(branch_id), "id_sede": row.get("id_sede")}
        if branch_id in duplicates or branch is None or credits is None or credits > 1e12:
            reason = ("duplicate_branch_assignment" if branch_id in duplicates else
                      "branch_not_in_registry" if branch is None else "invalid_branch_opportunity")
            response["excluded_branches"].append({**exclusion, "reason": reason})
            continue
        load = branch_load(credits, branch, statuses.get(branch_id), estimates.get(branch_id), request)
        branch_output = {**exclusion, "branch_code": branch.code, "load": load, "simpy_baseline": None}
        response["branches"].append(branch_output)
        if load["effective_capacity_visits"] is None:
            response["excluded_branches"].append({**exclusion, "reason": "operational_inputs_unavailable"})
            continue
        demand = ceil(load["total_workload_visits"])
        if demand > 5000 or total_load + demand > 20000 or len(solver_branches) >= 100:
            return {**response, "status": "unavailable", "reason": "scenario_exceeds_simulation_limits"}
        total_load += demand
        branch_output["simpy_baseline"] = _simulate_queue(load, request)
        staff = load["staff_present"]
        solver_branches.append({
            "id": str(branch_id), "available_staff": staff,
            "min_staff": min(staff, request.min_staff_per_branch), "demand": demand,
            "capacity": min(demand, load["pending_customers"] + load["additional_physical_capacity_visits"]),
        })
    if not solver_branches:
        return {**response, "reason": "no_branches_with_operational_inputs"}
    arcs, graph = _support_arcs(db, [UUID(branch["id"]) for branch in solver_branches])
    result = optimize_staffing({
        "branches": solver_branches, "transfers": arcs, "budget": request.budget,
        "horizon_minutes": request.horizon_minutes,
        "units_per_staff": response["branches"][0]["load"]["units_per_staff"],
        "value_per_served_unit": request.value_per_served_visit,
    })
    return {**response, "status": "simulated", "support_graph": {**graph, "edge_count": len(arcs)},
            "optimization": result}
