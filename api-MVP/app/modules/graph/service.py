from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.neo4j import driver
from app.modules.models import Branch, BranchSupport, Camera, Employee, QueueSystem, Region


def sync_graph(db: Session) -> None:
    """Idempotent PostgreSQL-to-Neo4j projection; PostgreSQL remains authoritative."""
    if not driver:
        raise RuntimeError("Neo4j is not configured")
    regions = list(db.scalars(select(Region)))
    branches = list(db.scalars(select(Branch)))
    employees = list(db.scalars(select(Employee)))
    cameras = list(db.scalars(select(Camera)))
    queues = list(db.scalars(select(QueueSystem)))
    supports = list(db.scalars(select(BranchSupport)))
    with driver.session() as session:
        session.run("CREATE CONSTRAINT region_id IF NOT EXISTS FOR (n:Region) REQUIRE n.id IS UNIQUE")
        session.run("CREATE CONSTRAINT branch_id IF NOT EXISTS FOR (n:Branch) REQUIRE n.id IS UNIQUE")
        session.run("CREATE CONSTRAINT employee_id IF NOT EXISTS FOR (n:Employee) REQUIRE n.id IS UNIQUE")
        session.run("CREATE CONSTRAINT camera_id IF NOT EXISTS FOR (n:Camera) REQUIRE n.id IS UNIQUE")
        session.run("CREATE CONSTRAINT queue_system_id IF NOT EXISTS FOR (n:QueueSystem) REQUIRE n.id IS UNIQUE")
        for region in regions:
            session.run("MERGE (n:Region {id:$id}) SET n.name=$name", id=str(region.id), name=region.name)
        for branch in branches:
            session.run("""MERGE (n:Branch {id:$id}) SET n.code=$code, n.name=$name,
                n.capacity=$capacity, n.opportunity_score=$opportunity, n.source=$source
                WITH n MATCH (r:Region {id:$region_id}) MERGE (n)-[:BELONGS_TO]->(r)""",
                id=str(branch.id), code=branch.code, name=branch.name, capacity=branch.capacity,
                opportunity=branch.opportunity_score, source="simulated" if branch.is_simulated else "real",
                region_id=str(branch.region_id))
        for employee in employees:
            session.run("""MERGE (n:Employee {id:$id}) SET n.role=$role, n.available=$available
                WITH n MATCH (b:Branch {id:$branch}) MERGE (n)-[:ASSIGNED_TO]->(b)""",
                id=str(employee.id), role=employee.role, available=employee.is_available,
                branch=str(employee.branch_id))
        for camera in cameras:
            session.run("""MERGE (n:Camera {id:$id}) SET n.external_ref=$ref
                WITH n MATCH (b:Branch {id:$branch}) MERGE (n)-[:MONITORS]->(b)""",
                id=str(camera.id), ref=camera.external_ref, branch=str(camera.branch_id))
        for queue in queues:
            session.run("""MERGE (n:QueueSystem {id:$id}) SET n.external_ref=$ref
                WITH n MATCH (b:Branch {id:$branch}) MERGE (n)-[:SERVES]->(b)""",
                id=str(queue.id), ref=queue.external_ref, branch=str(queue.branch_id))
        for edge in supports:
            session.run("""MATCH (a:Branch {id:$source}), (b:Branch {id:$target})
                MERGE (a)-[r:CAN_SUPPORT]->(b) SET r.distance_km=$distance,
                r.travel_time_minutes=$minutes, r.transfer_cost=$cost,
                r.max_transferable_staff=$max_staff, r.simulated=$simulated""",
                source=str(edge.source_branch_id), target=str(edge.target_branch_id),
                distance=edge.distance_km, minutes=edge.travel_time_minutes, cost=edge.transfer_cost,
                max_staff=edge.max_transferable_staff, simulated=edge.is_simulated)
