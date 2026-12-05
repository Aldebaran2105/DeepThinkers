"""Deterministic synthetic branch state and noisy, partial YOLO-style observations."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

import numpy as np


# x=[q,a,b]: physical waiting holders, physical holders in service, companions.
# The camera sees N=q+a+b; Wavetec's rows observe q and a. Virtual waiting
# customers stay offsite until called. A single camera total cannot identify b.
MEASUREMENT_MATRIX = np.array([[1.0, 1.0, 1.0],
                               [1.0, 0.0, 0.0],
                               [0.0, 1.0, 0.0]])


@dataclass
class Ticket:
    state: str = "waiting"
    companions: int = 0
    virtual: bool = False
    wait_ticks: int = 0
    service_ticks: int = 0


@dataclass
class BranchWorld:
    capacity: int
    staff: int
    rng: random.Random
    tickets: list[Ticket] = field(default_factory=list)
    completed_total: int = 0
    abandoned_total: int = 0
    started_total: int = 0

    @property
    def physical(self) -> int:
        return sum(1 + ticket.companions for ticket in self.tickets
                   if ticket.state in {"waiting", "serving"} and not ticket.virtual)

    def advance(self, *, arrival_probability: float = 0.72,
                interval_seconds: float = 5.0) -> dict:
        # Ticket transitions are governed by this branch's seeded RNG only.
        if not 0 <= arrival_probability <= 1 or interval_seconds <= 0:
            raise ValueError("arrival probability must be in [0, 1] and interval must be positive")
        completed_before, abandoned_before = self.completed_total, self.abandoned_total
        if self.rng.random() < 0.025:
            self.staff = max(0, self.staff + self.rng.choice((-1, 1)))
        serving_tickets = [ticket for ticket in self.tickets if ticket.state == "serving"]
        for ticket in serving_tickets[self.staff:]:
            ticket.state = "waiting"
            ticket.service_ticks = 0
        active_services = min(len(serving_tickets), self.staff)
        for ticket in list(self.tickets):
            if ticket.state == "waiting":
                ticket.wait_ticks += 1
            elif ticket.state == "serving":
                ticket.service_ticks += 1
            if (ticket.state == "waiting" and active_services < self.staff
                    and self.rng.random() < min(0.35, self.staff * 0.07)):
                ticket.state = "serving"
                active_services += 1
                # A virtual ticket becomes physically present when called to service.
                ticket.virtual = False
            elif ticket.state == "serving" and self.rng.random() < 0.18:
                ticket.state = "completed"
                self.completed_total += 1
                active_services -= 1
            elif ticket.state == "waiting" and self.rng.random() < 0.025:
                ticket.state = "abandoned"
                self.abandoned_total += 1
        self.tickets = [t for t in self.tickets if t.state in {"waiting", "serving"}]
        started = int(self.rng.random() < arrival_probability)
        if started:
            virtual = self.rng.random() < 0.3
            self.tickets.append(Ticket(companions=0 if virtual else int(self.rng.random() < 0.22),
                                       virtual=virtual))
            self.started_total += 1
        waiting = [t for t in self.tickets if t.state == "waiting"]
        serving = [t for t in self.tickets if t.state == "serving"]
        physical_waiting = [t for t in waiting if not t.virtual]
        physical_serving = [t for t in serving if not t.virtual]
        completed_delta = self.completed_total - completed_before
        wait_samples = sorted(t.wait_ticks * interval_seconds for t in waiting)
        service_samples = sorted(t.service_ticks * interval_seconds for t in serving)
        return {
            "physical": self.physical,
            "waiting": len(waiting),
            "serving": len(serving),
            "tickets_waiting": len(waiting),
            "tickets_in_service": len(serving),
            "tickets_total_active": len(waiting) + len(serving),
            "physical_waiting": sum(1 + t.companions for t in physical_waiting),
            "physical_serving": sum(1 + t.companions for t in physical_serving),
            "physical_waiting_tickets": len(physical_waiting),
            "physical_serving_tickets": len(physical_serving),
            "completed": self.completed_total,
            "abandoned": self.abandoned_total,
            "started_delta": started,
            "started_total": self.started_total,
            "completed_delta": completed_delta,
            "abandoned_delta": self.abandoned_total - abandoned_before,
            "virtual_tickets": sum(t.virtual and t.state == "waiting" for t in self.tickets),
            "staff": self.staff,
            "companions": sum(t.companions for t in self.tickets),
            "average_wait_seconds": (sum(t.wait_ticks for t in waiting) * interval_seconds / len(waiting)
                                     if waiting else 0.0),
            "p90_wait_seconds": (wait_samples[math.ceil(0.9 * len(wait_samples)) - 1]
                                 if wait_samples else 0.0),
            "average_service_seconds": (sum(t.service_ticks for t in serving) * interval_seconds / len(serving)
                                        if serving else 0.0),
            "p90_service_seconds": (service_samples[math.ceil(0.9 * len(service_samples)) - 1]
                                    if service_samples else 0.0),
            "staff_utilization": min(1.0, len(serving) / self.staff) if self.staff else 0.0,
            "productivity_completed_per_staff": completed_delta / self.staff if self.staff else 0.0,
        }


def observe(world: BranchWorld, latent: dict) -> dict:
    """Camera observes N=q+a+b; this synthetic model cannot distinguish people types."""
    rng = world.rng
    quality = rng.uniform(0.35, 1.0)
    occluded = rng.random() < 0.06
    disconnected = rng.random() < 0.015
    latency_ms = rng.uniform(35, 850)
    valid = not disconnected and not occluded and quality >= 0.45 and rng.random() >= 0.04
    observed = None
    if valid:
        observed = {"N": max(0, latent["physical"] + rng.gauss(0, 1.3))}
    return {"observed": observed, "valid": valid, "quality": quality,
            "occluded": occluded, "connected": not disconnected,
            "latency_ms": latency_ms, "source_mode": "MOCK",
            "measurement": "N=q+a+b", "synthetic": True}


def wavetec_observation(latent: dict, *, scenario: str, tick: int,
                        waiting_error_sd: float = 0.5, serving_error_sd: float = 0.5,
                        rng: random.Random | None = None) -> dict:
    """Wavetec independently measures physical q/a; virtual waiting customers are offsite.

    The camera sees only total N, so q/a/b identification depends on the noisy
    queue counts and the state assumptions; the camera cannot identify companions.
    """
    if any(not math.isfinite(sd) or sd < 0 for sd in (waiting_error_sd, serving_error_sd)):
        raise ValueError("Wavetec measurement error standard deviations must be nonnegative")
    rng = rng or random.Random(0)
    measured_waiting = max(0.0, latent["physical_waiting_tickets"] +
                           rng.gauss(0, waiting_error_sd))
    measured_serving = max(0.0, latent["physical_serving_tickets"] +
                           rng.gauss(0, serving_error_sd))
    return {**latent, "waiting_tickets": latent["tickets_waiting"],
            "active_services": latent["tickets_in_service"],
            "physical_waiting_tickets": measured_waiting,
            "physical_serving_tickets": measured_serving,
            "completed_tickets": latent["completed_delta"],
            "active_desks": min(latent["staff"], latent["tickets_in_service"]),
            "average_wait_seconds": latent["average_wait_seconds"],
            "p90_wait_seconds": latent.get("p90_wait_seconds", 0.0),
            "average_service_seconds": latent["average_service_seconds"],
            "p90_service_seconds": latent.get("p90_service_seconds", 0.0),
            "scenario": scenario, "tick": tick, "source_mode": "MOCK", "synthetic": True}


def kalman_measurement_vector(camera: dict | None, queue: dict) -> np.ndarray:
    """Return z=[camera N, Wavetec q, Wavetec a]; absent channels are NaN/masked."""
    def value(source: dict, name: str) -> float:
        result = source.get(name)
        return np.nan if result is None else result

    return np.array([
        value(camera, "N") if camera is not None else np.nan,
        value(queue, "physical_waiting_tickets"),
        value(queue, "physical_serving_tickets"),
    ], dtype=float)


def sensor_health(*, connected: bool, valid: bool, valid_observations: int,
                  warmup_observations: int = 6) -> str:
    if not connected:
        return "OFFLINE"
    if valid_observations < warmup_observations:
        return "WARMING_UP"
    return "HEALTHY" if valid else "DEGRADED"


def arrival_probability_for_branch(branch_code: str, branch_index: int,
                                   profiles: dict[str, float] | None = None) -> float:
    """Use explicit branch overrides or stable alternating congested/idle profiles.

    The caller orders branches by code, making the default assignment independent
    of process hash randomization and repeatable across restarts.
    """
    if profiles and branch_code in profiles:
        probability = float(profiles[branch_code])
    else:
        # Seed-demo support arcs connect even-indexed branches to the next odd one,
        # so idle origins can support congested targets by default.
        probability = 0.18 if branch_index % 2 == 0 else 0.98
    if not 0 <= probability <= 1 or not math.isfinite(probability):
        raise ValueError("branch arrival probabilities must be finite values in [0, 1]")
    return probability


def business_hours_open(at: datetime, opening: time, closing: time,
                        timezone_name: str = "UTC") -> bool:
    """Half-open local business interval [opening, closing); UTC is the default zone."""
    if at.tzinfo is None:
        raise ValueError("business-hours timestamp must be timezone-aware")
    if opening == closing:
        raise ValueError("business opening and closing times must differ")
    zone = timezone.utc if timezone_name.upper() in {"UTC", "Z"} else ZoneInfo(timezone_name)
    local_time = at.astimezone(zone).timetz().replace(tzinfo=None)
    if opening < closing:
        return opening <= local_time < closing
    return local_time >= opening or local_time < closing
