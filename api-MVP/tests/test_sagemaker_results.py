import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, settings
from app.core.dependencies import current_user
from app.database.postgres import Base, get_db
from app.integrations.sagemaker_results import CSV_COLUMNS, EXTERNAL_IDS, DemandResults, ResultsError, fetch_results
from app.modules.models import Branch, Region, Role
from app.modules.predictions import results
from app.modules.predictions.results import (
    SageMakerBranchMapping,
    SageMakerRefreshState,
    SageMakerSnapshot,
    read_snapshot,
    read_status,
    refresh,
)
from app.modules.predictions.results_router import router


@pytest.fixture
def cfg():
    return Settings(sagemaker_results_enabled=True, sagemaker_results_attempts=1)


@pytest.fixture
def official():
    counts = [1355, 1350, 1353, 1340, 1339, 1340, 1373, 1370, 1357, 1347]
    return {
        "cohort_size": 68248,
        "expected_count": 13524,
        "as_of": "2025-09-30T00:00:00Z",
        "model_version": "ebm-rff-mediana-acotada-v1",
        "prediction_month": "2025-10",
        "assignment": "simulated",
        "branches": [
            {"id_sede": branch, "clientes_asignados": 6824 if i < 2 else 6825, "total_estimado": counts[i]}
            for i, branch in enumerate(sorted(EXTERNAL_IDS))
        ],
    }


def csv_bytes(payload):
    return (",".join(CSV_COLUMNS) + "\n" + "".join(
        f"{row['id_sede']},{row['clientes_asignados']},{row['total_estimado']}\n"
        for row in reversed(payload["branches"])
    )).encode()


def client_for(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def serve(payload, request):
    if request.url.path.endswith(".json"):
        return httpx.Response(200, json=payload)
    return httpx.Response(200, content=csv_bytes(payload))


@pytest.fixture
def sessions():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine)
    engine.dispose()


def test_retries_temporary_error_and_matches_csv(cfg, official):
    cfg.sagemaker_results_attempts = 2
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(503) if len(calls) == 1 else serve(official, request)

    async def scenario():
        async with client_for(handler) as http:
            result, verification = await fetch_results(http, cfg)
        assert result.expected_count == 13524
        assert result.cohort_size == 68248
        assert verification == "json_csv"
        assert [path.rsplit("/", 1)[-1] for path in calls] == [
            "resumen.json", "resumen.json", "demanda-por-sede.csv",
        ]

    asyncio.run(scenario())


def test_csv_outage_allows_valid_json(cfg, official):
    async def scenario():
        async with client_for(lambda req: httpx.Response(503) if req.url.path.endswith(".csv")
                              else serve(official, req)) as http:
            result, verification = await fetch_results(http, cfg)
        assert result.prediction_month == "2025-10"
        assert verification == "json_only"

    asyncio.run(scenario())


@pytest.mark.parametrize("mutation", ["duplicate_id", "wrong_sum", "string_count", "extra_field"])
def test_rejects_invalid_json(cfg, official, mutation):
    if mutation == "duplicate_id":
        official["branches"][0]["id_sede"] = official["branches"][1]["id_sede"]
    elif mutation == "wrong_sum":
        official["expected_count"] += 1
    elif mutation == "string_count":
        official["expected_count"] = str(official["expected_count"])
    elif mutation == "extra_field":
        official["branches"][0]["unexpected"] = "not public schema"

    async def scenario():
        async with client_for(lambda req: serve(official, req)) as http:
            with pytest.raises(ResultsError, match="json_invalid"):
                await fetch_results(http, cfg)

    asyncio.run(scenario())


def test_snapshot_dedup_ttl_backoff_and_fallback(cfg, official, sessions):
    async def scenario():
        with sessions() as db:
            assert read_snapshot(db) is None
            async with client_for(lambda req: serve(official, req)) as http:
                first = await refresh(db, client=http, cfg=cfg)
                official["branches"].reverse()
                duplicate = await refresh(db, client=http, cfg=cfg)
            assert first["refresh"] == "updated"
            assert duplicate["refresh"] == "unchanged"
            assert first["snapshot_id"] == duplicate["snapshot_id"]
            assert db.scalar(select(func.count(SageMakerSnapshot.id))) == 1
            assert all(branch["branch_id"] is None for branch in read_snapshot(db)["branches"])

            def mismatch(req):
                if req.url.path.endswith(".csv"):
                    return httpx.Response(200, content=csv_bytes(official).replace(b",1355", b",1356"))
                return serve(official, req)

            async with client_for(mismatch) as http:
                assert (await refresh(db, force=False, client=http, cfg=cfg))["refresh"] == "skipped"
                state = db.get(SageMakerRefreshState, 1)
                state.last_success_at = datetime.now(UTC) - timedelta(seconds=cfg.sagemaker_results_ttl_seconds + 1)
                db.commit()
                assert read_status(db, cfg)["reason"] == "ttl_expired"
                fallback = await refresh(db, force=False, client=http, cfg=cfg)
                assert fallback["reason"] == "json_csv_mismatch"
                assert fallback["status"] == "stale"
                assert fallback["snapshot_id"] == first["snapshot_id"]
                assert (await refresh(db, force=False, client=http, cfg=cfg))["refresh"] == "skipped"
        with sessions() as db:
            assert read_snapshot(db)["expected_count"] == 13524
            assert read_status(db, cfg)["status"] == "stale"

    asyncio.run(scenario())


def test_json_outage_without_snapshot_is_unavailable(cfg, sessions):
    async def scenario():
        with sessions() as db:
            async with client_for(lambda _: httpx.Response(503)) as http:
                status = await refresh(db, client=http, cfg=cfg)
            assert status["status"] == "unavailable"
            assert status["reason"] == "json_unavailable"
            assert read_snapshot(db) is None

    asyncio.run(scenario())


def test_db_only_routes_and_admin_guard(cfg, official, sessions, monkeypatch):
    async def ingest():
        with sessions() as db:
            async with client_for(lambda req: serve(official, req)) as http:
                await refresh(db, client=http, cfg=cfg)

    asyncio.run(ingest())
    branch_id = uuid4()
    verified_catalog_id = uuid4()
    with sessions() as db:
        region = Region(name="Test")
        db.add(region)
        db.flush()
        db.add(Branch(id=branch_id, code="VERIFIED_TEST", name="Test", address="Test",
                      region_id=region.id, capacity=10))
        db.add(Branch(id=verified_catalog_id, code="LIM-006", name="Agencia Jesús María",
                      address="Test", region_id=region.id, capacity=10))
        db.flush()
        db.add(SageMakerBranchMapping(external_id="at", branch_id=branch_id))
        db.commit()

    app = FastAPI()
    app.include_router(router)

    def db_override():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[current_user] = lambda: SimpleNamespace(role=Role.ANALYST)
    monkeypatch.setattr(settings, "sagemaker_results_enabled", True)
    fetch_calls = []

    async def mock_fetch(*_):
        fetch_calls.append(True)
        return DemandResults.model_validate_json(httpx.Response(200, json=official).content), "json_csv"

    monkeypatch.setattr(results, "fetch_results", mock_fetch)
    with TestClient(app) as client:
        full = client.get("/predictions/demand").json()
        assert full["assignment"] == "simulated"
        assert full["branches"][0]["branch_id"] == str(branch_id)
        assert full["branches"][1]["branch_id"] is None
        assert full["branches"][2]["branch_id"] == str(verified_catalog_id)
        single = client.get(f"/predictions/demand/{branch_id}").json()
        assert single["branches"] == [full["branches"][0]]
        assert client.get(f"/predictions/demand/{uuid4()}").status_code == 404
        assert client.get("/predictions/status").json()["snapshot_id"] == full["snapshot_id"]
        assert client.post("/predictions/refresh").status_code == 403
        assert fetch_calls == []
        app.dependency_overrides[current_user] = lambda: SimpleNamespace(role=Role.ADMIN)
        assert client.post("/predictions/refresh").json()["refresh"] == "unchanged"
        assert fetch_calls == [True]
