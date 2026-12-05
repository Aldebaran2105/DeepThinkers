from uuid import UUID

from sqlalchemy import select

from app.core.config import settings
from app.modules.models import Branch, BranchStatus
from app.modules.predictions.commercial import branch_load, latest_occupancy_estimates
from app.modules.predictions.results import read_demand


def credit_projection(db):
    empty = {"available": False, "status": "unavailable", "source": "sagemaker_processing",
             "value": None, "branches": []}
    if not settings.sagemaker_results_enabled:
        return empty
    snapshot = read_demand(db)
    if snapshot.get("snapshot_id") is None:
        return {**empty, **snapshot}
    total = snapshot["expected_count"]
    cohort = snapshot["cohort_size"]
    ordered = sorted(snapshot["branches"], key=lambda row: (-row["total_estimado"], row["id_sede"]))
    ids = [UUID(row["branch_id"]) for row in ordered if row.get("branch_id")]
    branches = {str(branch.id): branch for branch in db.scalars(select(Branch).where(Branch.id.in_(ids)))}
    statuses = {str(row.branch_id): row for row in db.scalars(
        select(BranchStatus).where(BranchStatus.branch_id.in_(ids)))}
    estimates = {str(key): row for key, row in latest_occupancy_estimates(db, ids).items()}
    rows = []
    for row in ordered:
        assigned, expected = row["clientes_asignados"], row["total_estimado"]
        key = row.get("branch_id")
        load = branch_load(expected, branches[key], statuses.get(key), estimates.get(key)) if key in branches else {}
        rows.append({**row, "expected_disbursement_rate": expected / assigned if assigned else None,
                     "share_of_opportunity": expected / total if total else None,
                     "opportunity_rank": len(rows) + 1 if key else None,
                     "commercial_capacity_available_visits": load.get("effective_capacity_visits"),
                     "capacity_gap_visits": load.get("gap_visits"),
                     "commercial_priority": load.get("priority"), "commercial_scenario": load or None})
    return {**snapshot, "available": True, "source": "sagemaker_processing", "value": total,
            "unit": "expected_disbursement_customers", "historical_demo": True,
            "expected_disbursement_rate": total / cohort if cohort else None, "branches": rows}
