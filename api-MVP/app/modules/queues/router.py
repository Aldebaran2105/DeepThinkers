import simpy
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.dependencies import current_user
from app.modules.models import User

router = APIRouter(prefix="/simulations", tags=["simulations"])


class QueueSimulation(BaseModel):
    arrival_rate_per_hour: float = Field(ge=0)
    service_rate_per_hour_per_advisor: float = Field(gt=0)
    active_advisors: int = Field(ge=0)
    pending_customers: int = Field(ge=0)
    horizon_minutes: int = Field(gt=0, le=1440)
    seed: int = 0
    service_type: str = "general"
    companions: int = Field(default=0, ge=0)
    virtual_tickets: int = Field(default=0, ge=0)


def erlang_c(arrival_rate: float, service_rate: float, servers: int) -> dict:
    if arrival_rate < 0 or service_rate <= 0 or servers < 0:
        raise ValueError("rates must be nonnegative, service rate positive, and servers nonnegative")
    if servers == 0:
        stable = arrival_rate == 0
        return {"stable": stable, "utilization": 0.0 if stable else None,
                "probability_wait": 0.0 if stable else 1.0,
                "mean_wait_hours": 0.0 if stable else None,
                "expected_queue_length": 0.0 if stable else None,
                "mean_system_time_hours": 0.0 if stable else None}
    if arrival_rate == 0:
        return {"stable": True, "utilization": 0.0, "probability_wait": 0.0,
                "mean_wait_hours": 0.0, "expected_queue_length": 0.0,
                "mean_system_time_hours": 1 / service_rate}
    offered = arrival_rate / service_rate
    rho = offered / servers
    if rho >= 1:
        return {"stable": False, "utilization": rho, "probability_wait": 1.0,
                "mean_wait_hours": None, "expected_queue_length": None,
                "mean_system_time_hours": None}
    # Recurrence avoids factorials and remains finite for large server counts.
    term = 1.0
    terms = [term]
    for n in range(1, servers + 1):
        term *= offered / n
        if n < servers:
            terms.append(term)
    tail = term / (1 - rho)
    scale = max(max(terms), tail)
    p_wait = (tail / scale) / (sum(value / scale for value in terms) + tail / scale)
    mean_wait = p_wait / (servers * service_rate - arrival_rate)
    return {"stable": True, "utilization": rho, "probability_wait": p_wait,
            "mean_wait_hours": mean_wait, "expected_queue_length": arrival_rate * mean_wait,
            "mean_system_time_hours": mean_wait + 1 / service_rate}


def simulate_transient(data: QueueSimulation) -> dict:
    import random

    rng = random.Random(data.seed)
    env = simpy.Environment()
    if data.active_advisors == 0:
        waiting = data.pending_customers + data.virtual_tickets
        arrivals = 0
        elapsed = 0.0
        while data.arrival_rate_per_hour:
            elapsed += rng.expovariate(data.arrival_rate_per_hour) * 60
            if elapsed >= data.horizon_minutes:
                break
            arrivals += 1
        waiting += arrivals
        return {"served": 0, "remaining_waiting": waiting, "mean_wait_minutes": None,
                "p90_wait_minutes": None, "abandoned": 0, "arrivals": arrivals,
                "decongestion_minutes": None, "physical_occupancy_from_companions": None,
                "note": "No advisors available; all current and new tickets remain waiting."}
    resource = simpy.Resource(env, capacity=max(1, data.active_advisors))
    waiting = data.pending_customers + data.virtual_tickets
    served = 0
    waited = []

    def customer(arrived):
        nonlocal waiting, served
        waiting += 1
        with resource.request() as request:
            yield request
            waiting -= 1
            waited.append(env.now - arrived)
            yield env.timeout(rng.expovariate(data.service_rate_per_hour_per_advisor) * 60)
            served += 1

    for _ in range(data.pending_customers + data.virtual_tickets):
        env.process(customer(0.0))

    def arrivals():
        while True:
            yield env.timeout(rng.expovariate(data.arrival_rate_per_hour) * 60)
            env.process(customer(env.now))

    if data.arrival_rate_per_hour:
        env.process(arrivals())
    env.run(until=data.horizon_minutes)
    return {"served": served, "remaining_waiting": waiting, "mean_wait_minutes": sum(waited) / len(waited) if waited else None}


@router.post("/queue")
def queue_simulation(data: QueueSimulation, _: User = Depends(current_user)):
    analytic = erlang_c(data.arrival_rate_per_hour, data.service_rate_per_hour_per_advisor, data.active_advisors)
    transient = simulate_transient(data)
    return {"source": "simulated", "service_type": data.service_type, "companions": data.companions,
            "virtual_tickets_in_initial_queue": data.virtual_tickets, "analytic": analytic, "transient": transient}
