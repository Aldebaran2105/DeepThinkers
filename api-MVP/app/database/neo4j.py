from neo4j import GraphDatabase

from app.core.config import settings

driver = GraphDatabase.driver(
    settings.neo4j_uri,
    auth=(settings.neo4j_user, settings.neo4j_password),
) if settings.neo4j_password else None


def verify_graph() -> bool:
    if driver is None:
        return False
    driver.verify_connectivity()
    return True
