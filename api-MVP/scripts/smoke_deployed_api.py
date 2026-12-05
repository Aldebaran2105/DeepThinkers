"""Authenticated integration smoke test; prints representative synthetic API data, never tokens."""

from __future__ import annotations

import os
import time
import uuid
from datetime import UTC, datetime

import httpx
from sqlalchemy import select

from app.database.postgres import SessionLocal
from app.modules.models import Camera

BASE = os.getenv("BLB_API_BASE_URL", "http://127.0.0.1:8080/api/v1").rstrip("/")


def main() -> None:
    password = os.environ["DEMO_ADMIN_PASSWORD"]
    sensor_key = os.environ["SENSOR_API_KEY"]
    with httpx.Client(timeout=20) as client:
        health = client.get(BASE.removesuffix("/api/v1") + "/health/ready")
        health.raise_for_status()
        login = client.post(f"{BASE}/auth/login", json={
            "email": "admin@blb-demo.com", "password": password,
        })
        login.raise_for_status()
        token = login.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        branches_response = client.get(f"{BASE}/branches", headers=headers)
        branches_response.raise_for_status()
        branches = branches_response.json()
        assert branches, "seed did not create branches"
        branch_id = branches[0]["id"]

        dashboard = client.get(f"{BASE}/dashboard/summary", headers=headers)
        dashboard.raise_for_status()
        graph = client.get(f"{BASE}/graph", headers=headers)
        graph.raise_for_status()
        occupancy_url = f"{BASE}/analytics/occupancy"
        params = {"branch_id": branch_id, "granularity": "raw"}
        queue_url = f"{BASE}/analytics/queues"
        for _ in range(60):
            occupancy = client.get(occupancy_url, params=params, headers=headers)
            occupancy.raise_for_status()
            first_series = occupancy.json().get("series", [])
            queues = client.get(queue_url, params={"branch_id": branch_id}, headers=headers)
            queues.raise_for_status()
            if first_series and queues.json().get("series"):
                break
            time.sleep(2)
        else:
            raise AssertionError("simulator did not populate occupancy and Wavetec history")

        endpoint_samples = {}
        for name in ("opportunity", "savings", "privacy", "model-performance"):
            response = client.get(f"{BASE}/analytics/{name}", headers=headers)
            response.raise_for_status()
            endpoint_samples[name] = response.json()

        recommendations = client.get(f"{BASE}/recommendations", headers=headers)
        recommendations.raise_for_status()
        queue_sim = client.post(f"{BASE}/simulations/queue", headers=headers, json={
            "arrival_rate_per_hour": 14, "service_rate_per_hour_per_advisor": 6,
            "active_advisors": 3, "pending_customers": 5, "horizon_minutes": 30,
            "seed": 2026, "companions": 2,
        })
        queue_sim.raise_for_status()
        optimization = client.post(f"{BASE}/optimization/resources", headers=headers, json={
            "scenario": {
                "branches": [
                    {"id": "A", "available_staff": 3, "min_staff": 1, "demand": 5, "capacity": 50},
                    {"id": "B", "available_staff": 1, "min_staff": 1, "demand": 30, "capacity": 50},
                ],
                "transfers": [{"origin": "A", "target": "B", "max_staff": 1,
                               "travel_minutes": 10, "cost": 15}],
                "horizon_minutes": 60, "units_per_staff": 10, "budget": 100,
                "value_per_served_unit": 1, "currency": "PEN",
            },
        })
        optimization.raise_for_status()

        with SessionLocal() as db:
            camera = db.scalar(select(Camera).where(Camera.branch_id == uuid.UUID(branch_id)))
            assert camera, "seed did not create camera"
            camera_id = camera.id
        telemetry = client.post(f"{BASE}/telemetry/yolo", headers={"X-Sensor-Key": sensor_key}, json={
            "event_id": str(uuid.uuid4()), "branch_id": branch_id, "camera_id": str(camera_id),
            "timestamp": datetime.now(UTC).isoformat(), "interval_seconds": 5,
            "people_count": 7, "entries": None, "exits": None, "sensor_quality": 0.8,
            "processing_latency_ms": 100, "frames_processed": 25, "frames_discarded": 1,
            "source_mode": "MOCK", "model_version": None,
        })
        telemetry.raise_for_status()

        time.sleep(6)
        later = client.get(occupancy_url, params=params, headers=headers)
        later.raise_for_status()
        latest = later.json()["series"][-1]["time"]
        assert latest != first_series[-1]["time"], "simulator history did not advance"

        # Emit only safe, representative operational data. Never print access tokens/passwords.
        print({
            "health": health.json(),
            "login": {"status": "passed", "token_type": login.json()["token_type"]},
            "dashboard": dashboard.json(),
            "graph": {"source": graph.json().get("source"), "nodes": len(graph.json().get("nodes", [])),
                      "edges": len(graph.json().get("edges", [])),
                      "sample_node": (graph.json().get("nodes") or [None])[0]},
            "occupancy_sample": first_series[-1],
            "queues_sample": queues.json()["series"][-1],
            "opportunity": endpoint_samples["opportunity"],
            "savings": endpoint_samples["savings"],
            "privacy": endpoint_samples["privacy"],
            "model_performance": endpoint_samples["model-performance"],
            "recommendations_count": len(recommendations.json()),
            "queue_simulation": queue_sim.json(),
            "optimization": optimization.json(),
            "telemetry": telemetry.json(),
            "simulator_advanced": {"previous": first_series[-1]["time"], "latest": latest},
        })


if __name__ == "__main__":
    main()
