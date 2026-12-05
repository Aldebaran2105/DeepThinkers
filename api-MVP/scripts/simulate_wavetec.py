"""Generate deterministic synthetic Wavetec-shaped telemetry; not vendor or empirical data."""

import argparse
import json
import random


def simulate(seed: int, steps: int) -> list[dict]:
    rng = random.Random(seed)
    waiting = virtual = 0
    rows = []
    for step in range(steps):
        arrivals = rng.randrange(5)
        virtual += rng.randrange(2)
        completed = min(waiting + arrivals, rng.randrange(4))
        waiting = max(0, waiting + arrivals - completed)
        virtual = max(0, virtual - completed)
        rows.append({"step": step, "waiting_tickets": waiting, "active_services": completed,
                     "virtual_tickets": virtual, "completed_tickets": completed,
                     "active_desks": min(completed, 4), "source": "simulated"})
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--steps", type=int, default=60)
    args = parser.parse_args()
    print(json.dumps({"source": "simulated", "seed": args.seed, "records": simulate(args.seed, args.steps)}))
