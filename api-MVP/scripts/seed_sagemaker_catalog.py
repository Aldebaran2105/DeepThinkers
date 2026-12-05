"""Add only missing demo identities; never relabel or transfer operational history."""

from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import func, or_, select

from app.database.neo4j import driver
from app.database.postgres import SessionLocal
from app.modules.models import Branch, Region
from app.modules.predictions.branch_mapping import NEW_DEMO_BRANCHES, resolve_branch_ids
from app.modules.predictions.results import SageMakerBranchMapping


def ensure_catalog(db):
    region = db.scalar(select(Region).where(Region.name == "Lima Metropolitana"))
    if region is None:
        raise RuntimeError("The BLB base Lima catalog must be seeded first")
    rows = []
    for _, (code, name, capacity) in NEW_DEMO_BRANCHES.items():
        bare_name = name.removeprefix("Agencia ")
        candidates = db.scalars(select(Branch).where(or_(Branch.code == code,
                                func.lower(Branch.name).in_([name.lower(), bare_name.lower()])))).all()
        if candidates:
            if len(candidates) != 1 or (candidates[0].code, candidates[0].name,
                                       candidates[0].is_simulated) != (code, name, True):
                raise RuntimeError(f"Conflicting catalog identity: {code}")
            rows.append(candidates[0])
        else:
            branch = Branch(id=uuid5(NAMESPACE_URL, f"blb:catalog:sagemaker:{code}"),
                            code=code, name=name, address=f"{bare_name}, Lima, Perú",
                            region_id=region.id, capacity=capacity, is_simulated=True)
            db.add(branch)
            rows.append(branch)
    db.flush()
    return rows


def ensure_graph(session, rows):
    def project(tx):
        for row in rows:
            candidates = tx.run("MATCH (b:Branch) WHERE b.id=$id OR b.code=$code "
                                "OR toLower(b.name) IN $names RETURN b.id AS id, b.code AS code, b.name AS name",
                                id=str(row.id), code=row.code,
                                names=[row.name.lower(), row.name.removeprefix("Agencia ").lower()]).data()
            if candidates and candidates != [{"id": str(row.id), "code": row.code, "name": row.name}]:
                raise RuntimeError(f"Conflicting Neo4j identity: {row.code}")
            result = tx.run("MATCH (r:Region {id:$region}) MERGE (b:Branch {id:$id}) "
                            "ON CREATE SET b.code=$code, b.name=$name, b.capacity=$capacity, b.source='simulated' "
                            "MERGE (b)-[:BELONGS_TO]->(r) RETURN b.id AS id",
                            region=str(row.region_id), id=str(row.id), code=row.code,
                            name=row.name, capacity=row.capacity).single()
            if result is None:
                raise RuntimeError("Lima region is missing in Neo4j")
    session.execute_write(project)


def main():
    if driver is None:
        raise RuntimeError("Neo4j must be configured for catalog projection")
    with SessionLocal() as db, driver.session() as graph:
        rows = ensure_catalog(db)
        mapped = resolve_branch_ids(db)
        if len(mapped) != 10:
            raise RuntimeError(f"Catalog identity check matched {len(mapped)}/10 branches")
        existing = dict(db.execute(select(SageMakerBranchMapping.external_id,
                                          SageMakerBranchMapping.branch_id)).all())
        for external_id, branch_id in mapped.items():
            if external_id not in existing and branch_id not in existing.values():
                db.add(SageMakerBranchMapping(external_id=external_id, branch_id=branch_id))
            elif existing.get(external_id) != branch_id:
                raise RuntimeError(f"Conflicting persisted SageMaker mapping: {external_id}")
        db.flush()
        ensure_graph(graph, rows)
        db.commit()
        print(f"SageMaker catalog: {len(mapped)} identities, {len(rows)} additive demo agencies")


if __name__ == "__main__":
    main()
