"""Verified bridge between Amplify's simulated branch IDs and BLB's catalog.

Evidence: main at ae144ea, ``infra/dashboard/src/demo.ts:initialBranches``;
Amplify ``demo/sagemaker/demanda-por-sede.csv`` (``ID_SEDE``); EC2 BLB
us-east-1, read-only SSM invocations 23defed9-724a-4551-a06c-08d2a2c9a7e2
and ab240ff3-55e6-4c58-bdd8-63b83d8acaf6 (2026-12-05).
PostgreSQL ``branches`` and Neo4j ``:Branch`` agreed on code, name and UUID.
The six associations below match identity by name (with the catalog's
``Agencia `` prefix), not by row order or code suffix.

Four additional identities were absent from both stores. The additive catalog
seed creates them using the frontend's demo names and capacities. San Borja,
Lince, Magdalena and Cercado de Lima remain distinct legacy branches.
"""

import logging
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.modules.models import Branch

_LOGGER = logging.getLogger(__name__)
NEW_DEMO_BRANCHES = {
    "at": ("LIM-DEMO-AT", "Agencia Ate", 70),
    "co": ("LIM-DEMO-CO", "Agencia Comas", 75),
    "ln": ("LIM-DEMO-LN", "Agencia Los Olivos", 80),
    "sm": ("LIM-DEMO-SM", "Agencia San Miguel", 65),
}
_VERIFIED_BRANCHES = {
    "jm": ("LIM-006", "Agencia Jesús María"),
    "lm": ("LIM-004", "Agencia La Molina"),
    "mi": ("LIM-002", "Agencia Miraflores"),
    "pb": ("LIM-009", "Agencia Pueblo Libre"),
    "si": ("LIM-001", "Agencia San Isidro"),
    "su": ("LIM-003", "Agencia Surco"),
    **{key: (code, name) for key, (code, name, _) in NEW_DEMO_BRANCHES.items()},
}


def resolve_branch_ids(db: Session) -> dict[str, UUID]:
    """Return external ID -> current UUID only for unambiguous code/name pairs."""
    codes, names = zip(*_VERIFIED_BRANCHES.values(), strict=True)
    stmt = select(Branch.id, Branch.code, Branch.name).where(
        or_(Branch.code.in_(codes), Branch.name.in_(names))
    )
    with db.no_autoflush:
        rows = db.execute(stmt).all()

    resolved = {}
    for external_id, (code, name) in _VERIFIED_BRANCHES.items():
        candidates = [row for row in rows if row.code == code or row.name == name]
        if len(candidates) == 1 and (candidates[0].code, candidates[0].name) == (code, name):
            resolved[external_id] = candidates[0].id
        elif candidates:
            _LOGGER.warning("Conflicting branch identity for %s (expected code %s)", external_id, code)
    return resolved
