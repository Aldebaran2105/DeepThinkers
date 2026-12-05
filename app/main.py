"""API HTTP del backend TADQ (un solo EC2)."""
import json
import os
import threading
from pathlib import Path

from fastapi import Body, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app import pipeline, store

BASE = Path(__file__).resolve().parents[1]
RUNS_ROOT = Path(os.environ.get("TADQ_RUNS_ROOT", BASE / "deploy_data"))
DATA_DIR = Path(os.environ.get("TADQ_DATA_DIR", BASE / "datos"))
CONFIGS_DIR = Path(os.environ.get("TADQ_CONFIGS_DIR", BASE / "configs"))
STATIC_DIR = Path(__file__).resolve().parent / "static"

DEV_EVAL = os.environ.get("TADQ_DEV_EVAL", "1") != "0"
MAX_CONCURRENT = max(1, int(os.environ.get("TADQ_MAX_CONCURRENT", "1")))
ORIGIN = os.environ.get("TADQ_ORIGIN", "*")

app = FastAPI(title="TADQ Backend", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if ORIGIN == "*" else [ORIGIN],
    allow_methods=["*"],
    allow_headers=["*"],
)
_semaphore = threading.Semaphore(MAX_CONCURRENT)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health():
    return {"status": "ok", "service": "tadq-backend"}


@app.get("/uploads/status")
def uploads_status():
    return {
        "data_dir": str(DATA_DIR),
        "missing": pipeline.missing_files(DATA_DIR),
        "files": pipeline.file_hashes(DATA_DIR),
    }


@app.post("/uploads")
async def uploads(files: list[UploadFile] = File(...)):
    saved = []
    for upload in files:
        name = Path(upload.filename or "").name
        if name not in pipeline.REQUIRED:
            raise HTTPException(400, f"archivo no permitido: {name}")
        payload = await upload.read()
        if not payload:
            raise HTTPException(400, f"archivo vacio: {name}")
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        (DATA_DIR / name).write_bytes(payload)
        saved.append({"name": name, "bytes": len(payload), "sha256": pipeline.sha_bytes(payload)})
    return {"saved": saved, "missing": pipeline.missing_files(DATA_DIR)}


@app.post("/runs")
def start_run(payload: dict | None = Body(default=None)):
    method = (payload or {}).get("method", "v7_full")
    if method not in pipeline.METHODS:
        raise HTTPException(400, f"metodo no reconocido: {method} (usa {pipeline.METHODS})")
    missing = pipeline.missing_files(DATA_DIR)
    if missing:
        raise HTTPException(400, {"error": "faltan archivos", "missing": missing})
    if not _semaphore.acquire(blocking=False):
        raise HTTPException(429, "ya hay una corrida en curso; espera a que termine")

    try:
        run_id = store.create_run(RUNS_ROOT, method)
    except Exception as exc:  # noqa: BLE001
        _semaphore.release()
        raise HTTPException(500, f"no se pudo registrar la corrida: {exc}") from exc

    def worker():
        try:
            store.update_run(RUNS_ROOT, run_id, status="running", stage="start", progress=1)
            result = pipeline.execute(
                run_id, DATA_DIR, CONFIGS_DIR, RUNS_ROOT, method, DEV_EVAL,
                lambda stage, pct: store.update_run(
                    RUNS_ROOT, run_id, stage=stage, progress=pct
                ),
            )
            store.update_run(
                RUNS_ROOT, run_id, status="succeeded", stage="done", progress=100,
                result=json.dumps(result, ensure_ascii=False),
            )
        except Exception as exc:  # noqa: BLE001
            store.update_run(
                RUNS_ROOT, run_id, status="failed", stage="error", progress=100,
                error=f"{type(exc).__name__}: {exc}",
            )
        finally:
            _semaphore.release()

    threading.Thread(target=worker, name=f"tadq-{run_id}", daemon=True).start()
    return {"run_id": run_id, "status": "queued", "method": method}


@app.get("/runs")
def runs(limit: int = 50):
    return {"runs": store.list_runs(RUNS_ROOT, limit)}


@app.get("/runs/{run_id}")
def run_status(run_id: str):
    run = store.get_run(RUNS_ROOT, run_id)
    if run is None:
        raise HTTPException(404, "corrida no encontrada")
    if run.get("result"):
        try:
            run["result"] = json.loads(run["result"])
        except json.JSONDecodeError:
            pass
    return run


@app.get("/runs/{run_id}/result")
def run_result(run_id: str):
    run = store.get_run(RUNS_ROOT, run_id)
    if run is None:
        raise HTTPException(404, "corrida no encontrada")
    if run["status"] != "succeeded" or not run.get("result"):
        raise HTTPException(409, f"la corrida esta en estado {run['status']}")
    return json.loads(run["result"])


@app.get("/runs/{run_id}/submission")
def run_submission(run_id: str):
    path = RUNS_ROOT / "outputs" / run_id / "submission.csv"
    if not path.is_file():
        raise HTTPException(404, "submission.csv no disponible")
    return FileResponse(path, media_type="text/csv", filename=f"tadq_{run_id}.csv")
