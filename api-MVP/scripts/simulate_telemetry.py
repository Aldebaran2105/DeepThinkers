import argparse
import random
import time
from datetime import UTC, datetime

from sqlalchemy import select

from app.database.postgres import SessionLocal
from app.modules.models import Branch
from app.modules.telemetry.router import accept_simulated


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--interval", type=float, default=5)
    parser.add_argument("--events", type=int, default=0, help="0 means continue until stopped")
    args = parser.parse_args()
    if args.interval < 0.1:
        parser.error("--interval must be >= 0.1 seconds")
    rng = random.Random(args.seed)
    count = 0
    occupancy = {}
    waiting = {}
    virtual = {}
    while not args.events or count < args.events:
        with SessionLocal() as db:
            branches = list(db.scalars(select(Branch).order_by(Branch.code)))
            if not branches:
                raise SystemExit("No branches. Run scripts/seed_demo.py first.")
            for branch in branches:
                if rng.random() < 0.05:
                    continue  # reproducible transient sensor outage
                physical = occupancy.setdefault(branch.id, int(branch.capacity * .35))
                queue = waiting.setdefault(branch.id, rng.randint(0, 8))
                virtual_queue = virtual.setdefault(branch.id, rng.randint(0, 4))
                new_customers = rng.randint(0, 5)
                companions = sum(rng.choices([0, 1, 2], [0.72, 0.23, 0.05])[0] for _ in range(new_customers))
                entries = new_customers + companions
                exits = rng.randint(0, min(5, physical + entries))
                physical = max(0, min(branch.capacity + 15, physical + entries - exits))
                served = min(queue + new_customers, rng.randint(0, 4))
                queue = max(0, queue + new_customers - served)
                virtual_arrivals = rng.randint(0, 2)
                virtual_queue = max(0, virtual_queue + virtual_arrivals - min(virtual_queue, served))
                occupancy[branch.id] = physical
                waiting[branch.id] = queue
                virtual[branch.id] = virtual_queue
                observed = datetime.now(UTC)
                accept_simulated(db, branch.id, "yolo", observed,
                    {"people_count": physical, "entries": entries, "exits": exits,
                     "companions_estimate": companions},
                    round(rng.uniform(.75, 1.0), 3))
                accept_simulated(db, branch.id, "wavetec", observed,
                    {"waiting_tickets": queue, "active_services": served,
                     "virtual_tickets": virtual_queue, "completed_tickets": served,
                     "average_wait_seconds": rng.randint(30, 1200), "active_desks": max(1, served)}, None)
        count += 1
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
