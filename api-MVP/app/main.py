import asyncio
from contextlib import asynccontextmanager
from contextlib import suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.logging import configure_logging
from app.database.neo4j import driver
from app.modules.analytics.router import router as analytics_router
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.branches.router import router as branches_router
from app.modules.branches.recommendations import router as recommendations_router
from app.modules.graph.router import router as graph_router
from app.modules.demo.router import router as demo_router
from app.modules.occupancy.router import router as occupancy_router
from app.modules.optimization.router import router as optimization_router
from app.modules.predictions.router import router as predictions_router
from app.modules.predictions.results import refresh_loop
from app.modules.predictions.results_router import router as prediction_results_router
from app.modules.queues.router import router as queues_router
from app.modules.telemetry.router import router as telemetry_router
from app.modules.users.router import router as users_router

configure_logging()


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(refresh_loop()) if settings.sagemaker_results_enabled else None
    try:
        yield
    finally:
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        if driver:
            driver.close()


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
cors_wildcard = "*" in settings.cors_origins
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                   allow_credentials=not cors_wildcard, allow_methods=["GET", "POST", "OPTIONS"],
                   allow_headers=["Authorization", "Content-Type", "X-Sensor-Key", "X-CSRF-Token"])

for router in (auth_router, users_router, branches_router, graph_router, telemetry_router,
                occupancy_router, predictions_router, prediction_results_router, queues_router, optimization_router,
                analytics_router, demo_router, audit_router, recommendations_router):
    app.include_router(router, prefix=settings.api_prefix)


@app.get("/health/live", tags=["health"])
def live():
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"])
def ready():
    from sqlalchemy import text
    from app.database.postgres import engine

    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    graph_ok = False
    if driver:
        driver.verify_connectivity()
        graph_ok = True
    return {"status": "ok", "postgres": "ok", "neo4j": "ok" if graph_ok else "not_configured"}
