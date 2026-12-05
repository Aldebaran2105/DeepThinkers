"""Check the production HTTPS contract without persisting smoke credentials."""

import argparse
import secrets
from uuid import uuid4

import httpx
from sqlalchemy import delete

from app.core.security import hash_password
from app.database.postgres import SessionLocal
from app.modules.models import AuditLog, RefreshToken, Role, User


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="https://54.91.251.46/api/v1")
    parser.add_argument("--optimization-path", required=True)
    args = parser.parse_args()
    uid, password = uuid4(), secrets.token_urlsafe(32)
    email = f"release-{uid.hex}@example.com"
    with SessionLocal() as db:
        db.add(User(id=uid, email=email, password_hash=hash_password(password),
                    full_name="Temporary SageMaker release smoke", role=Role.ADMIN))
        db.commit()
    try:
        with httpx.Client(base_url=args.base, timeout=45) as client:
            origin = "https://main.d3h9c297ghvmyw.amplifyapp.com"
            for path, method, headers in (("/auth/login", "POST", "content-type"),
                                          ("/graph", "GET", "authorization")):
                preflight = client.options(path, headers={"Origin": origin,
                                           "Access-Control-Request-Method": method,
                                           "Access-Control-Request-Headers": headers})
                preflight.raise_for_status()
                assert preflight.headers["access-control-allow-origin"] in {"*", origin}
            login = client.post("/auth/login", json={"email": email, "password": password})
            login.raise_for_status()
            client.headers["Authorization"] = "Bearer " + login.json()["access_token"]

            def call(method, path, **kwargs):
                response = client.request(method, path, **kwargs)
                response.raise_for_status()
                return response.json()

            call("POST", "/predictions/refresh")
            dashboard = call("GET", "/dashboard/summary")
            nodes = call("GET", "/graph")["nodes"]
            opportunity = call("GET", "/analytics/opportunity")
            status = call("GET", "/predictions/status")
            branch_rows = opportunity["branches"]
            assert len(branch_rows) == 10 and len({row["branch_id"] for row in branch_rows}) == 10
            assert all(row["branch_id"] for row in branch_rows)
            for row in branch_rows:
                call("GET", "/predictions/demand/" + row["branch_id"])
            assert sum(node["data"]["credit_prediction"] is not None for node in nodes) == 10
            assert sum(row["total_estimado"] for row in branch_rows) == dashboard["credit_opportunity_total"]
            optimization = call("POST", args.optimization_path, json={})
            print({"cohort_size": opportunity["cohort_size"], "expected_count": opportunity["expected_count"],
                   "as_of": opportunity["as_of"], "prediction_month": opportunity["prediction_month"],
                   "model_version": opportunity["model_version"], "mapped_branches": len(branch_rows),
                   "graph_nodes": len(nodes), "sync_status": status.get("status"),
                   "optimization_status": optimization.get("status"),
                   "optimization_fields": sorted(optimization)})
    finally:
        with SessionLocal() as db:
            db.execute(delete(AuditLog).where(AuditLog.actor_id == uid))
            db.execute(delete(RefreshToken).where(RefreshToken.user_id == uid))
            db.execute(delete(User).where(User.id == uid))
            db.commit()


if __name__ == "__main__":
    main()
