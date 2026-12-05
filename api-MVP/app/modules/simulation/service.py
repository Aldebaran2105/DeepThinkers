"""One-process continuous simulation runner; all generated records are marked synthetic."""

from __future__ import annotations

import math
import os
import random
import time
import json
from datetime import UTC, datetime, timedelta
from datetime import time as clock_time

import numpy as np
from sqlalchemy import delete, func, select, text

from app.database.postgres import SessionLocal, engine
from app.modules.models import (Branch, BranchStatus, BranchSupport, OccupancyEstimate,
                                Recommendation, Simulation, TelemetryEvent)
from app.modules.occupancy.kalman import KalmanState, update
from app.modules.simulation.engine import (MEASUREMENT_MATRIX, BranchWorld, kalman_measurement_vector,
                                          arrival_probability_for_branch, business_hours_open,
                                          observe, sensor_health, wavetec_observation)

LOCK_KEY = 2_104_202_612


def run(*, interval: float = 5, hours: float = 1, seed: int = 2026,
        scenario: str = "steady", historical_ticks: int = 30,
        wavetec_waiting_error_sd: float | None = None,
        wavetec_serving_error_sd: float | None = None,
        arrival_profiles: dict[str, float] | None = None,
        business_open: str | None = None, business_close: str | None = None,
        business_timezone: str | None = None,
        simulated_value_per_served_unit: float | None = None) -> None:
    """Run until duration with PostgreSQL process lock.

    Wavetec standard deviations are configurable by arguments or
    SIM_WAVETEC_WAITING_ERROR_SD / SIM_WAVETEC_SERVING_ERROR_SD environment values.
    Business hours default to 09:00-17:00 UTC; configure the zone explicitly with
    business_timezone or SIM_BUSINESS_TIMEZONE (for example, America/Lima).
    SIM_VALUE_PER_SERVED_UNIT defaults to a synthetic PEN 2.50 per incremental
    served unit: demo planning input only, never observed savings or profit.
    """
    if interval < 1 or hours <= 0 or historical_ticks < 0:
        raise ValueError("interval >= 1, hours > 0, and historical_ticks >= 0 required")
    if scenario not in {"steady", "surge", "sensor_outage"}:
        raise ValueError("scenario must be steady, surge, or sensor_outage")
    waiting_error = (float(os.getenv("SIM_WAVETEC_WAITING_ERROR_SD", "0.5"))
                     if wavetec_waiting_error_sd is None else wavetec_waiting_error_sd)
    serving_error = (float(os.getenv("SIM_WAVETEC_SERVING_ERROR_SD", "0.5"))
                     if wavetec_serving_error_sd is None else wavetec_serving_error_sd)
    if any(not math.isfinite(sd) or sd < 0 for sd in (waiting_error, serving_error)):
        raise ValueError("Wavetec measurement error standard deviations must be nonnegative")
    arrival_profiles = _load_arrival_profiles(arrival_profiles)
    opening = clock_time.fromisoformat(business_open or os.getenv("SIM_BUSINESS_OPEN", "09:00"))
    closing = clock_time.fromisoformat(business_close or os.getenv("SIM_BUSINESS_CLOSE", "17:00"))
    timezone_name = business_timezone or os.getenv("SIM_BUSINESS_TIMEZONE", "UTC")
    if opening == closing:
        raise ValueError("business opening and closing times must differ")
    value_per_served_unit = (float(os.getenv("SIM_VALUE_PER_SERVED_UNIT", "2.5"))
        if simulated_value_per_served_unit is None else simulated_value_per_served_unit)
    if not math.isfinite(value_per_served_unit) or value_per_served_unit < 0:
        raise ValueError("simulated value per served unit must be finite and nonnegative")
    if engine.dialect.name != "postgresql":
        raise RuntimeError("continuous simulator requires PostgreSQL advisory locking")
    lock_connection = engine.connect()
    if not lock_connection.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": LOCK_KEY}).scalar():
        lock_connection.close()
        raise RuntimeError("another continuous simulator owns the advisory lock")
    try:
        with SessionLocal() as db:
            branches = list(db.scalars(select(Branch).order_by(Branch.code)))
            if not branches:
                raise RuntimeError("seed operational branches before starting the simulator")
            worlds = {b.id: BranchWorld(max(1, b.capacity), _staff(db, b.id),
                                        random.Random(seed + i)) for i, b in enumerate(branches)}
            arrival_by_branch = {b.id: arrival_probability_for_branch(b.code, i, arrival_profiles)
                                 for i, b in enumerate(branches)}
            filters = {b.id: KalmanState(np.array([2., 0., 0.]), np.eye(3) * 10)
                       for b in branches}
            stop_at = time.monotonic() + hours * 3600
            tick = 0
            # Seed a bounded historical warm-up using explicit synthetic timestamps.
            for _ in range(historical_ticks):
                _tick(db, branches, worlds, filters, scenario, tick, interval, arrival_by_branch,
                      waiting_error, serving_error, value_per_served_unit,
                      opening, closing, timezone_name,
                      datetime.now(UTC) - timedelta(seconds=(historical_ticks-tick)*interval))
                tick += 1
            while time.monotonic() < stop_at:
                started = time.monotonic()
                _tick(db, branches, worlds, filters, scenario, tick, interval, arrival_by_branch,
                      waiting_error, serving_error, value_per_served_unit,
                      opening, closing, timezone_name, datetime.now(UTC))
                tick += 1
                time.sleep(max(0, interval - (time.monotonic() - started)))
    finally:
        lock_connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": LOCK_KEY})
        lock_connection.close()


def _staff(db, branch_id) -> int:
    from app.modules.models import Employee
    return db.scalar(select(func.count()).select_from(Employee)
                     .where(Employee.branch_id == branch_id, Employee.is_available.is_(True))) or 0


def _load_arrival_profiles(profiles):
    """Read per-branch rates from arguments or SIM_BRANCH_ARRIVAL_PROFILES JSON."""
    if profiles is None:
        raw = os.getenv("SIM_BRANCH_ARRIVAL_PROFILES", "")
        profiles = json.loads(raw) if raw else {}
    if not isinstance(profiles, dict):
        raise ValueError("arrival profiles must be a JSON object keyed by branch code")
    normalized = {str(code): float(probability) for code, probability in profiles.items()}
    for probability in normalized.values():
        arrival_probability_for_branch("override", 0, {"override": probability})
    return normalized


def _tick(db, branches, worlds, filters, scenario, tick, interval, arrival_by_branch,
          waiting_error, serving_error, value_per_served_unit,
          opening, closing, timezone_name, now):
    operating = business_hours_open(now, opening, closing, timezone_name)
    for branch in branches:
        world = worlds[branch.id]
        arrival_probability = arrival_by_branch[branch.id] if operating else 0.0
        if operating and scenario == "surge" and tick % 30 < 10:
            arrival_probability += (1 - arrival_probability) * 0.25
        latent = world.advance(arrival_probability=arrival_probability,
                               interval_seconds=interval)
        latent["arrival_probability"] = arrival_probability
        latent["business_hours_open"] = operating
        sensor = observe(worlds[branch.id], latent)
        if scenario == "sensor_outage" and tick % 20 < 8:
            sensor.update(observed=None, valid=False, connected=False)
        state = filters[branch.id]
        obs = sensor["observed"]
        queue_payload = wavetec_observation(latent, scenario=scenario, tick=tick,
            waiting_error_sd=waiting_error, serving_error_sd=serving_error, rng=world.rng)
        measurement = kalman_measurement_vector(obs, queue_payload)
        quality = max(sensor["quality"], 0.1)
        measurement_covariance = np.diag([
            (1.3 / quality) ** 2, waiting_error ** 2, serving_error ** 2,
        ])
        updated = update(state, measurement, MEASUREMENT_MATRIX, measurement_covariance,
                         process_covariance=np.eye(3) * 0.15, observed=True,
                         count_update=bool(obs))
        filters[branch.id] = updated
        health = sensor_health(connected=sensor["connected"], valid=bool(obs),
                               valid_observations=updated.updates)
        db.add(TelemetryEvent(branch_id=branch.id, source="yolo", observed_at=now,
            payload={**sensor, "scenario": scenario, "tick": tick}, quality=sensor["quality"],
            is_simulated=True, processing_latency_ms=sensor["latency_ms"],
            frames_processed=1, frames_discarded=int(not sensor["valid"]), source_mode="MOCK",
            model_version=None))
        db.add(TelemetryEvent(branch_id=branch.id, source="wavetec", observed_at=now,
            payload=queue_payload, quality=None, is_simulated=True,
            interval_seconds=interval, source_mode="MOCK"))
        db.add(OccupancyEstimate(branch_id=branch.id,
            state={"q": float(updated.mean[0]), "a": float(updated.mean[1]),
                   "b": float(updated.mean[2]),
                   "physical": float(updated.mean.sum()), "waiting": float(updated.mean[0]),
                   "serving": float(updated.mean[1]), "source_mode": "MOCK", "synthetic": True,
                   "sensor_state": "observed" if obs else "predict_only", "health": health,
                   "valid_observations": updated.updates},
            uncertainty={"q_variance": float(updated.covariance[0, 0]),
                "a_variance": float(updated.covariance[1, 1]),
                "b_variance": float(updated.covariance[2, 2]),
                "physical_variance": float(np.ones(3) @ updated.covariance @ np.ones(3))},
            warmup=updated.warmup, observed_at=now, estimator="kalman_mock"))
        status = db.get(BranchStatus, branch.id)
        values = dict(physical_occupancy=latent["physical"], waiting_customers=latent["physical_waiting"],
                      customers_in_service=latent["physical_serving"], virtual_tickets=latent["virtual_tickets"],
                      staff_present=latent["staff"], operational_state="saturated" if latent["physical"] >= branch.capacity else "available",
                      data_source="MOCK", updated_at=now)
        if status is None:
            db.add(BranchStatus(branch_id=branch.id, **values))
        else:
            for key, value in values.items():
                setattr(status, key, value)
        db.add(Simulation(kind="operational_tick", source="MOCK",
            inputs={"branch": branch.code, "scenario": scenario, "tick": tick},
            result={"latent": latent, "sensor": sensor, "synthetic": True}, created_at=now))
    _recommend_from_graph(db, now, value_per_served_unit)
    if tick % 60 == 0:
        _prune_history(db, now)
    db.commit()


def _recommend_from_graph(db, now, value_per_served_unit):
    """Run existing optimizer only when real graph support records exist."""
    branches = list(db.scalars(select(Branch).order_by(Branch.code)))
    arcs = list(db.scalars(select(BranchSupport)))
    if len(branches) < 2 or not arcs:
        return
    statuses = {s.branch_id: s for s in db.scalars(select(BranchStatus))}
    people = {b.id: statuses[b.id].physical_occupancy for b in branches
              if b.id in statuses and statuses[b.id].physical_occupancy is not None}
    scenario_branches = [{"id": b.code,
        "available_staff": _available_staff(statuses.get(b.id)),
        "min_staff": min(1, _available_staff(statuses.get(b.id))),
        "demand": max(0, people.get(b.id, 0) - b.capacity // 2), "capacity": b.capacity}
        for b in branches]
    code_by_id = {b.id: b.code for b in branches}
    transfers = [{"origin": code_by_id[a.source_branch_id], "target": code_by_id[a.target_branch_id],
        "max_staff": a.max_transferable_staff, "travel_minutes": a.travel_time_minutes,
        "cost": a.transfer_cost} for a in arcs
        if a.source_branch_id in code_by_id and a.target_branch_id in code_by_id]
    if not transfers:
        return
    from app.modules.optimization.service import optimize_staffing
    result = optimize_staffing({"branches": scenario_branches, "transfers": transfers,
        "horizon_minutes": 60, "units_per_staff": 10, "budget": 1000,
        "value_per_served_unit": value_per_served_unit, "currency": "PEN"})
    if result.get("transfers"):
        rows = list(db.scalars(select(Recommendation).where(
            Recommendation.kind == "synthetic_staff_reallocation",
            Recommendation.status == "proposed").order_by(Recommendation.created_at.desc())))
        row = rows[0] if rows else None
        for duplicate in rows[1:]:
            db.delete(duplicate)
        content = _recommendation_content(result, value_per_served_unit)
        if row:
            row.content, row.created_at = content, now
        else:
            db.add(Recommendation(branch_id=None, kind="synthetic_staff_reallocation",
                                  content=content, status="proposed", created_at=now))


def _available_staff(status) -> int:
    """Current operational staff, including simulated temporary absences."""
    if status is None or status.staff_present is None:
        return 0
    return max(0, int(status.staff_present))


def _recommendation_content(result: dict, value_per_served_unit: float) -> dict:
    return {"result": result, "source": "MOCK", "synthetic": True,
        "provenance": {"value_per_served_unit": value_per_served_unit,
            "currency": "PEN", "unit": "incremental served unit",
            "assumption": "conservative synthetic demo planning input",
            "observed_savings_or_profit": False},
        "requires_human_approval": True}


def _prune_history(db, now):
    """Retain at most the latest 24 hours of simulator-specific time-series rows."""
    cutoff = now - timedelta(hours=24)
    db.execute(delete(TelemetryEvent).where(TelemetryEvent.is_simulated.is_(True),
        TelemetryEvent.source_mode == "MOCK", TelemetryEvent.observed_at < cutoff))
    db.execute(delete(OccupancyEstimate).where(OccupancyEstimate.estimator == "kalman_mock",
        OccupancyEstimate.observed_at < cutoff))
    db.execute(delete(Simulation).where(Simulation.source == "MOCK", Simulation.created_at < cutoff))
    db.execute(delete(Recommendation).where(Recommendation.kind == "synthetic_staff_reallocation",
        Recommendation.created_at < cutoff))
