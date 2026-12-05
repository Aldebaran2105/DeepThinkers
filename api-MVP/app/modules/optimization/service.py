"""Capacity-constrained branch staffing recommendations (simulation only)."""

from ortools.sat.python import cp_model


def _validate(scenario: dict) -> tuple[list[dict], list[dict]]:
    branches, transfers = scenario.get("branches", []), scenario.get("transfers", [])
    if not branches:
        raise ValueError("scenario.branches must not be empty")
    ids = {b["id"] for b in branches}
    if len(ids) != len(branches):
        raise ValueError("branch ids must be unique")
    for branch in branches:
        for key in ("available_staff", "min_staff", "demand", "capacity"):
            if int(branch[key]) < 0:
                raise ValueError(f"{key} must be non-negative")
        if branch["min_staff"] > branch["available_staff"]:
            raise ValueError("min_staff cannot exceed origin availability")
    for arc in transfers:
        if arc["origin"] not in ids or arc["target"] not in ids or arc["origin"] == arc["target"]:
            raise ValueError("transfer must connect two distinct scenario branches")
        if min(arc["max_staff"], arc["travel_minutes"]) < 0 or arc["cost"] < 0:
            raise ValueError("transfer limits, delay, and cost must be non-negative")
    return branches, transfers


def _metrics(branches: list[dict], moves: list[int], transfers: list[dict], scenario: dict) -> dict:
    staff = {b["id"]: b["available_staff"] for b in branches}
    cost = 0.0
    for n, arc in zip(moves, transfers):
        if n:
            staff[arc["origin"]] -= n
            staff[arc["target"]] += n
            cost += n * float(arc["cost"])
    served = 0
    for b in branches:
        usable = staff[b["id"]]
        # Staff arriving after the planning horizon cannot serve this demand.
        usable -= sum(n for n, arc in zip(moves, transfers)
                      if arc["target"] == b["id"] and arc["travel_minutes"] > scenario["horizon_minutes"])
        served += min(int(b["demand"]), int(b["capacity"]), max(0, usable * scenario["units_per_staff"]))
    return {"served_demand": served, "unserved_demand": sum(b["demand"] for b in branches) - served,
            "transfer_cost": cost, "staff_by_branch": staff}


def optimize_staffing(scenario: dict) -> dict:
    branches, transfers = _validate(scenario)
    horizon = int(scenario.get("horizon_minutes", 480))
    units = int(scenario.get("units_per_staff", 10))
    budget = float(scenario.get("budget", 0))
    if horizon < 0 or units < 0 or budget < 0:
        raise ValueError("horizon, units_per_staff, and budget must be non-negative")
    scenario = {**scenario, "horizon_minutes": horizon, "units_per_staff": units}
    baseline = _metrics(branches, [0] * len(transfers), transfers, scenario)
    model = cp_model.CpModel()
    moves = [model.NewIntVar(0, min(int(t["max_staff"]), int(next(
        b["available_staff"] - b["min_staff"] for b in branches if b["id"] == t["origin"]
    )), 0 if int(t["travel_minutes"]) > horizon else int(t["max_staff"])), f"move_{i}")
        for i, t in enumerate(transfers)]
    for branch in branches:
        outgoing = [moves[i] for i, t in enumerate(transfers) if t["origin"] == branch["id"]]
        incoming = [moves[i] for i, t in enumerate(transfers)
                    if t["target"] == branch["id"] and t["travel_minutes"] <= horizon]
        model.Add(sum(outgoing) <= int(branch["available_staff"]) - int(branch["min_staff"]))
    served_vars = []
    for branch in branches:
        outgoing = [moves[i] for i, arc in enumerate(transfers) if arc["origin"] == branch["id"]]
        incoming = [moves[i] for i, arc in enumerate(transfers)
                    if arc["target"] == branch["id"] and int(arc["travel_minutes"]) <= horizon]
        max_staff = int(branch["available_staff"]) + sum(
            int(arc["max_staff"]) for arc in transfers
            if arc["target"] == branch["id"] and int(arc["travel_minutes"]) <= horizon
        )
        staff_after = model.NewIntVar(int(branch["min_staff"]), max_staff,
                                      f"staff_{branch['id']}")
        model.Add(staff_after == int(branch["available_staff"]) + sum(incoming) - sum(outgoing))
        service_capacity = model.NewIntVar(0, max_staff * units,
                                           f"service_capacity_{branch['id']}")
        model.Add(service_capacity == staff_after * units)
        served = model.NewIntVar(0, min(int(branch["demand"]), int(branch["capacity"])),
                                 f"served_{branch['id']}")
        model.AddMinEquality(served, [int(branch["demand"]), int(branch["capacity"]),
                                      service_capacity])
        served_vars.append(served)
    minimum_served = int(scenario.get("minimum_total_served", 0))
    if minimum_served < 0:
        raise ValueError("minimum_total_served must be non-negative")
    if minimum_served:
        model.Add(sum(served_vars) >= minimum_served)
    model.Add(sum(int(t["cost"] * 100) * moves[i] for i, t in enumerate(transfers))
              <= int(budget * 100))
    # Maximize net simulated value: incremental served credits × assumed value less transfer cost.
    value = float(scenario.get("value_per_served_unit", 0))
    scale = 100
    objective_terms = [int(round(value * scale)) * served for served in served_vars]
    objective_terms.extend(-int(round(float(arc["cost"]) * scale)) * moves[i]
                           for i, arc in enumerate(transfers))
    model.Maximize(sum(objective_terms))
    solver = cp_model.CpSolver()
    status = solver.Solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {"status": "infeasible", "recommendation": None, "baseline": baseline,
                "financial_assumptions": _assumptions(scenario)}
    allocations = [solver.Value(m) for m in moves]
    optimized = _metrics(branches, allocations, transfers, scenario)
    # Fair baseline policies use the same cost/value assumptions and serve limits.
    greedy = _greedy(branches, transfers, scenario, budget)
    return {"status": "proposed", "requires_human_approval": True,
            "transfers": [{**arc, "staff": n} for arc, n in zip(transfers, allocations) if n],
            "optimized": optimized, "baseline_no_transfer": baseline, "baseline_greedy": greedy,
            "financial_assumptions": _assumptions(scenario),
            "simulated_net_value": (optimized["served_demand"] - baseline["served_demand"]) * value
            - optimized["transfer_cost"]}


def _greedy(branches: list[dict], transfers: list[dict], scenario: dict, budget: float) -> dict:
    """Simple benefit/cost transfer baseline under identical operational constraints."""
    remaining = budget
    moves = [0] * len(transfers)
    outgoing = {b["id"]: int(b["available_staff"]) - int(b["min_staff"]) for b in branches}
    incoming_room = {b["id"]: max(0, int(b["capacity"]) // max(1, scenario["units_per_staff"])
                                   - int(b["available_staff"])) for b in branches}
    for i in sorted(range(len(transfers)), key=lambda j: (transfers[j]["cost"], j)):
        arc = transfers[i]
        if arc["travel_minutes"] > scenario["horizon_minutes"]:
            continue
        n = min(int(arc["max_staff"]), outgoing[arc["origin"]], incoming_room[arc["target"]],
                int(remaining // max(float(arc["cost"]), 0.01)))
        moves[i] = max(0, n)
        outgoing[arc["origin"]] -= max(0, n)
        incoming_room[arc["target"]] -= max(0, n)
        remaining -= max(0, n) * float(arc["cost"])
    return _metrics(branches, moves, transfers, scenario)


def _assumptions(scenario: dict) -> dict:
    return {"simulated": True, "currency": scenario.get("currency", "PEN"),
            "value_per_served_unit": float(scenario.get("value_per_served_unit", 0)),
            "transfer_costs_from_scenario": True,
            "accounting": "incremental served units valued once, less transfer costs; excludes revenue/profit already booked"}
