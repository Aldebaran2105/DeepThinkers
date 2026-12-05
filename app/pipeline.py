"""Pipeline TADQ v7_full ejecutado en el contenedor: train -> dev -> infer -> CSV."""
import hashlib
import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from tadq.data import DATE, LOT, RESERVED, VALUE, Y, load_competition, sha
from tadq.delivery import counts, validate_csv
from tadq.evaluation import metrics, partitions
from tadq.research.v7 import fit_models, infer

REQUIRED = (
    "entrenamiento.csv",
    "prueba.csv",
    "mapa_lotes_reto3.csv",
    "plantilla_envio_reto3.csv",
    "diccionario.xlsx",
)

METHODS = ("v7_full", "v7_simple", "guard_only")


def missing_files(data_dir: Path):
    return [name for name in REQUIRED if not (Path(data_dir) / name).is_file()]


def sha_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def file_hashes(data_dir: Path):
    return {name: sha(Path(data_dir) / name) for name in REQUIRED
            if (Path(data_dir) / name).is_file()}


def _dev_metric(train, fields, cfg, frozen):
    """MAE de desarrollo: entrena con la historia previa y evalua el ultimo mes."""
    dates = train[DATE]
    months = sorted(dates.dt.to_period("M").unique())
    if len(months) < 2:
        return None
    val_month = months[-1]
    periods = dates.dt.to_period("M")
    tr, va = train[periods < val_month], train[periods == val_month]
    if tr.empty or va.empty:
        return None
    bundle = fit_models(tr, fields, cfg)
    probs, _ = infer(bundle, va, "v7_full")
    y = va[Y].to_numpy()
    folds = list(partitions(len(y), 20, frozen["partition_seeds"]))
    report = metrics(y, probs, folds, 20, probability=False)
    mae14 = float(np.mean([row["mae14"] for row in report["partitions"]]))
    return dict(month=str(val_month), mae=report["mae"], mae14=mae14,
                abs_rate_error=report["abs_rate_error"])


def execute(run_id, data_dir, configs_dir, runs_root, method, dev_eval, on_update):
    data_dir = Path(data_dir)
    configs_dir = Path(configs_dir)
    runs_root = Path(runs_root)

    def step(stage, pct):
        on_update(stage, pct)

    missing = missing_files(data_dir)
    if missing:
        raise ValueError("Faltan archivos de entrada: " + ", ".join(missing))
    if method not in METHODS:
        raise ValueError(f"Metodo no reconocido: {method}")

    step("config", 5)
    cfg = json.loads((configs_dir / "v7.json").read_text(encoding="utf-8"))
    frozen = json.loads((configs_dir / "frozen.json").read_text(encoding="utf-8"))

    step("load", 15)
    train, test, fields, labels = load_competition(data_dir, frozen["competition"])
    if set(fields) & RESERVED:
        raise ValueError("Variable reservada en predictores: " + str(set(fields) & RESERVED))
    if test[DATE].nunique() != 1:
        raise ValueError("prueba.csv debe tener un unico corte objetivo")

    run_dir = runs_root / "runs" / run_id
    art_dir = runs_root / "artifacts" / run_id
    out_dir = runs_root / "outputs" / run_id
    for path in (run_dir, art_dir, out_dir):
        if path.exists():
            raise ValueError(f"La ruta de la corrida ya existe: {path}")
        path.mkdir(parents=True)

    started = time.perf_counter()
    step("train", 30)
    train_started = time.perf_counter()
    bundle = fit_models(train, fields, cfg)
    model_path = art_dir / "model.joblib"
    joblib.dump(bundle, model_path)
    fit_seconds = time.perf_counter() - train_started

    dev = None
    if dev_eval:
        step("dev_eval", 55)
        dev = _dev_metric(train, fields, cfg, frozen)

    step("infer", 70)
    infer_started = time.perf_counter()
    probs, quality = infer(bundle, test, method)
    template = pd.read_csv(data_dir / "plantilla_envio_reto3.csv", dtype={LOT: "string"})
    if len(template) != frozen["competition"]["lots"]:
        raise ValueError("La plantilla no tiene el numero de lotes esperado")
    values = counts(probs, labels, template[LOT])
    infer_seconds = time.perf_counter() - infer_started

    step("reconcile", 85)
    submission = out_dir / "submission.csv"
    template.assign(**{VALUE: values}).to_csv(
        submission, index=False, lineterminator="\n"
    )

    step("validate", 92)
    validate_csv(submission, data_dir / "plantilla_envio_reto3.csv",
                 data_dir / "mapa_lotes_reto3.csv")

    step("publish", 97)
    result = dict(
        run_id=run_id,
        method=method,
        status="succeeded",
        csv_path=str(submission),
        csv_sha256=sha(submission),
        model_sha256=sha(model_path),
        total=int(values.sum()),
        rate=float(probs.mean()),
        counts={str(k): int(v) for k, v in zip(template[LOT], values)},
        quality=quality,
        development=dev,
        history=sorted(train[DATE].dt.strftime("%Y-%m").unique()),
        target_month=str(test[DATE].iloc[0].to_period("M")),
        fingerprints=file_hashes(data_dir),
        config_sha256=sha(configs_dir / "v7.json"),
        timings=dict(fit_s=round(fit_seconds, 3),
                     infer_s=round(infer_seconds, 3),
                     total_s=round(time.perf_counter() - started, 3)),
    )
    (out_dir / "result.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    step("done", 100)
    return result
