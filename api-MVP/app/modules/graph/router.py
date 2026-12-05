from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import current_user
from app.database.neo4j import driver
from app.database.postgres import get_db
from app.modules.analytics.credit import credit_projection
from app.modules.analytics.router import _latest_by_branch
from app.modules.models import (Branch, BranchStatus, BranchSupport, OccupancyEstimate,
                                Recommendation, TelemetryEvent, User)

router = APIRouter(prefix="/graph", tags=["graph"])


@router.get("")
def graph(_: User = Depends(current_user), db: Session = Depends(get_db)):
    branches = list(db.scalars(select(Branch).order_by(Branch.code)))
    credit = credit_projection(db)
    predictions = {row["branch_id"]: row for row in credit["branches"] if row.get("branch_id")}
    statuses_by_id = {str(s.branch_id): s for s in db.scalars(select(BranchStatus))}
    estimates = {str(key): row for key, row in _latest_by_branch(db, OccupancyEstimate, "branch_id").items()}
    queues = {str(key): row for key, row in _latest_by_branch(
        db, TelemetryEvent, "branch_id", where=(TelemetryEvent.source == "wavetec",)).items()}

    def enrich(nodes):
        for node in nodes:
            key = node["id"]
            row, estimate = predictions.get(key), estimates.get(key)
            queue, status = queues.get(key), statuses_by_id.get(key)
            occupancy = estimate.state.get("physical") if estimate else None
            capacity = node["data"]["capacity"]
            node["data"].update(
                credit_opportunity=row["total_estimado"] if row else None,
                credit_prediction=({**row, "model_version": credit["model_version"],
                                    "prediction_month": credit["prediction_month"],
                                    "assignment": credit["assignment"], "historical_demo": True} if row else None),
                assigned_customers=row["clientes_asignados"] if row else None,
                expected_disbursement_rate=row["expected_disbursement_rate"] if row else None,
                commercial_priority=row["commercial_priority"] if row else None,
                opportunity_rank=row["opportunity_rank"] if row else None,
                capacity_gap_visits=row["capacity_gap_visits"] if row else None,
                kalman_estimated_occupancy=occupancy,
                kalman_source=("MOCK_KALMAN" if estimate.state.get("synthetic") else "kalman") if estimate else None,
                pending_tickets=queue.payload.get("waiting_tickets") if queue else None,
                queue_source=("MOCK_WAVETEC" if queue.is_simulated else "WAVETEC") if queue else None,
                available_advisors=status.staff_present if status else None,
                advisor_source=status.data_source if status else None,
                utilization=occupancy / capacity if occupancy is not None and capacity else None,
            )
        return nodes

    recommendation_edges = _recommendation_edges(db, branches)
    if not driver:
        statuses = {s.branch_id: s for s in statuses_by_id.values()}
        nodes = [{"id": str(branch.id), "type": "branch", "position": {"x": 0, "y": 0},
            "data": {"label": branch.name, "code": branch.code, "capacity": branch.capacity,
                "occupancy": statuses[branch.id].physical_occupancy if branch.id in statuses else None,
                "occupancy_source": statuses[branch.id].data_source if branch.id in statuses else "unavailable",
                "occupancy_synthetic": bool(branch.id in statuses and
                                             statuses[branch.id].data_source == "MOCK"),
                "operational_status": statuses[branch.id].operational_state
                    if branch.id in statuses else "unknown",
                "credit_opportunity": None, "source": "postgres_registry"}}
            for branch in branches]
        edges = [{"id": f"support-{arc.source_branch_id}-{arc.target_branch_id}",
            "source": str(arc.source_branch_id), "target": str(arc.target_branch_id),
            "type": "support", "data": {"distance_km": arc.distance_km,
                "travel_time_minutes": arc.travel_time_minutes, "transfer_cost": arc.transfer_cost,
                "max_transferable_staff": arc.max_transferable_staff,
                "simulated": arc.is_simulated}}
            for arc in db.scalars(select(BranchSupport))]
        edges.extend(recommendation_edges)
        return {"nodes": enrich(nodes), "edges": edges,
                "source": "simulated" if any(branch.is_simulated for branch in branches) else "real"}
    with driver.session() as session:
        result = session.run("""
            MATCH (b:Branch)
            OPTIONAL MATCH (b)-[r:CAN_SUPPORT]->(other:Branch)
            RETURN b.id AS id, b.code AS code, b.name AS name, b.capacity AS capacity,
                   b.opportunity_score AS opportunity_score, b.source AS source,
                   collect(CASE WHEN other IS NULL THEN null ELSE {
                     id: other.id, distance_km: r.distance_km,
                     travel_time_minutes: r.travel_time_minutes,
                     transfer_cost: r.transfer_cost,
                     max_transferable_staff: r.max_transferable_staff,
                     simulated: r.simulated
                   } END) AS supports ORDER BY code
        """).data()
    statuses = {s.branch_id: s for s in statuses_by_id.values()}
    nodes = []
    for row in result:
        branch = next((b for b in branches if str(b.id) == row["id"]), None)
        status = statuses.get(branch.id) if branch else None
        nodes.append({"id": row["id"], "type": "branch", "position": {"x": 0, "y": 0},
                      "data": {"label": row["name"], "code": row["code"], "capacity": row["capacity"],
                                "occupancy": status.physical_occupancy if status else None,
                                "occupancy_source": status.data_source if status else "unavailable",
                                "occupancy_synthetic": bool(status and status.data_source == "MOCK"),
                                "operational_status": status.operational_state if status else "unknown",
                                "credit_opportunity": row["opportunity_score"], "source": row["source"]}})
    edges = []
    for row in result:
        edges.extend({"id": f"support-{row['id']}-{edge['id']}", "source": row["id"], "target": edge["id"],
                      "type": "support", "data": {k: v for k, v in edge.items() if k != "id"}}
                      for edge in row["supports"] if edge)
    edges.extend(recommendation_edges)
    return {"nodes": enrich(nodes), "edges": edges,
            "source": "simulated" if any(b.is_simulated for b in branches) else "real"}


def _recommendation_edges(db: Session, branches: list[Branch]) -> list[dict]:
    """Project proposed mock moves as view-only edges; never mutate support/staff records."""
    ids_by_code = {branch.code: str(branch.id) for branch in branches}
    recommendations = db.scalars(select(Recommendation).where(
        Recommendation.kind == "synthetic_staff_reallocation",
        Recommendation.status == "proposed").order_by(Recommendation.created_at.desc()))
    edges = []
    for recommendation in recommendations:
        content = recommendation.content or {}
        result = content.get("result", {})
        optimized = result.get("optimized", {})
        baseline = result.get("baseline_no_transfer", {})
        impact = {
            "served_demand_delta": (optimized.get("served_demand", 0)
                                     - baseline.get("served_demand", 0)),
            "simulated_net_value": result.get("simulated_net_value"),
        }
        for move in result.get("transfers", []):
            source, target = ids_by_code.get(move.get("origin")), ids_by_code.get(move.get("target"))
            if not source or not target:
                continue
            staff = int(move.get("staff", 0))
            unit_cost = float(move.get("cost", 0))
            edges.append({"id": f"recommendation-{recommendation.id}-{source}-{target}",
                "source": source, "target": target, "type": "recommendation",
                "data": {"status": recommendation.status, "provenance": "MOCK",
                    "synthetic": True, "resource": "staff", "resource_count": staff,
                    "unit_cost": unit_cost, "estimated_cost": staff * unit_cost,
                    "impact": impact, "requires_human_approval": True}})
    return edges
