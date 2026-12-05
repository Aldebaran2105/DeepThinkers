import os
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select

from app.core.security import hash_password
from app.database.postgres import SessionLocal
from app.modules.graph.service import sync_graph
from app.modules.models import (Branch, BranchStatus, BranchSupport, Camera, Employee, QueueSystem,
                                RefreshToken, Region, Role, User)
from scripts.seed_sagemaker_catalog import ensure_catalog

NAMES = ["San Isidro", "Miraflores", "Surco", "La Molina", "San Borja", "Jesús María",
         "Lince", "Magdalena", "Pueblo Libre", "Cercado de Lima"]


def stable_id(kind: str, name: str):
    return uuid5(NAMESPACE_URL, f"oportunia-demo:{kind}:{name}")


def main():
    password = os.environ.get("DEMO_ADMIN_PASSWORD", "")
    if len(password) < 12:
        raise SystemExit("Set DEMO_ADMIN_PASSWORD (minimum 12 chars); no default demo credential is created")
    with SessionLocal() as db:
        region = db.scalar(select(Region).where(Region.name == "Lima Metropolitana"))
        if not region:
            region = Region(id=stable_id("region", "lima"), name="Lima Metropolitana")
            db.add(region)
            db.flush()
        admin = db.scalar(select(User).where(User.email.in_(
            ("admin@blb-demo.com", "admin@blb.local"))))
        if not admin:
            db.add(User(id=stable_id("user", "admin"), email="admin@blb-demo.com",
                        full_name="BLB Demo Admin", password_hash=hash_password(password), role=Role.ADMIN))
        else:
            admin.email = "admin@blb-demo.com"
            admin.password_hash = hash_password(password)
            db.query(RefreshToken).filter(RefreshToken.user_id == admin.id,
                                          RefreshToken.revoked_at.is_(None)).update(
                {"revoked_at": datetime.now(UTC)}, synchronize_session=False)
        branches = []
        advisor_counts = (3, 1, 2, 1, 3, 1, 2, 1, 3, 1)
        for i, name in enumerate(NAMES):
            branch = db.scalar(select(Branch).where(Branch.code == f"LIM-{i+1:03d}"))
            if not branch:
                branch = Branch(id=stable_id("branch", name), code=f"LIM-{i+1:03d}",
                    name=f"Agencia {name}", address=f"{name}, Lima, Perú", region_id=region.id,
                    capacity=40 + (i % 4) * 10, opportunity_score=round(0.25 + (i % 5) * .13, 2), is_simulated=True)
                db.add(branch)
                db.flush()
                db.add(BranchStatus(branch_id=branch.id, operational_state="available", data_source="simulated"))
                db.add(Camera(id=stable_id("camera", name), external_ref=f"DEMO-CAM-{i+1:03d}", branch_id=branch.id))
                db.add(QueueSystem(id=stable_id("queue", name), external_ref=f"DEMO-QUEUE-{i+1:03d}", branch_id=branch.id))
            for advisor_index in range(advisor_counts[i]):
                external_ref = (f"DEMO-EMP-{i+1:03d}" if advisor_index == 0
                                else f"DEMO-EMP-{i+1:03d}-{advisor_index+1:02d}")
                if not db.scalar(select(Employee).where(Employee.external_ref == external_ref)):
                    db.add(Employee(id=stable_id("employee", external_ref), external_ref=external_ref,
                                    branch_id=branch.id))
            branches.append(branch)
        db.flush()
        for i in range(0, len(branches), 2):
            source, target = branches[i], branches[(i + 1) % len(branches)]
            existing = db.scalar(select(BranchSupport).where(BranchSupport.source_branch_id == source.id,
                                                            BranchSupport.target_branch_id == target.id))
            if not existing:
                db.add(BranchSupport(source_branch_id=source.id, target_branch_id=target.id,
                    distance_km=2.0 + i, travel_time_minutes=10 + i * 2, transfer_cost=20 + i * 3,
                    max_transferable_staff=2, is_simulated=True))
        ensure_catalog(db)
        db.commit()
        sync_graph(db)
    print("Seeded simulated Lima demo entities; graph sync complete")


if __name__ == "__main__":
    main()
