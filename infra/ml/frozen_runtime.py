import argparse
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from scipy.stats import ks_2samp

from tadq.data import CATS, DATE, ID, LOT, RESERVED, VALUE, Y, load_competition, require, sha
from tadq.delivery import counts, validate_csv
from tadq.research.final_portfolio import fit, infer


INPUTS = (
    "entrenamiento.csv", "prueba.csv", "mapa_lotes_reto3.csv",
    "plantilla_envio_reto3.csv", "diccionario.xlsx",
)
CONFIGS = (
    "final_competitive_research/screen.json", "v7.json", "frozen.json",
    "autonomous/screen.json", "acceleration/micro.json",
)
SELECTION = "final_competitive_research/delivery_selection.json"
MODEL = "ebm_cap"
MODEL_VERSION = "ebm-rff-mediana-acotada-v1"
REFERENCE_MONTHS = ["2025-05", "2025-06", "2025-07", "2025-08"]
COHORT_AS_OF = "2025-09-30"
COHORT_SIZE = 68_248
BRANCH_FILE = "asignacion_sedes.csv"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")


def verify_model_config(config_dir):
    selection = read_json(config_dir / SELECTION)
    require(selection["candidates"] == [MODEL], "La selección congelada no coincide con el modelo operativo.")
    for name in CONFIGS:
        normalized = (config_dir / name).read_bytes().replace(b"\r\n", b"\n")
        require(sha256(normalized).hexdigest() == selection["sha256"][f"configs/{name}"], "Una configuración congelada cambió.")


def feature_drift(train, cohort, fields):
    statistics = {}
    for field in fields:
        before, after = train[field], cohort[field]
        reference, current = before.dropna(), after.dropna()
        distance = None
        if field in CATS:
            measure = "total_variation"
            if not reference.empty and not current.empty:
                left, right = reference.value_counts(normalize=True).align(
                    current.value_counts(normalize=True), fill_value=0,
                )
                distance = float((left - right).abs().sum() / 2)
        else:
            measure = "ks"
            if not reference.empty and not current.empty:
                distance = float(ks_2samp(reference, current, method="asymp").statistic)
        statistics[field] = {
            "measure": measure,
            "distance": distance,
            "reference_missing": float(before.isna().mean()),
            "cohort_missing": float(after.isna().mean()),
        }
    return statistics


def branch_assignments(path, cohort_ids):
    mapping = pd.read_csv(path, dtype="string")
    require(list(mapping) == [ID, "ID_SEDE"], "Esquema de sedes incorrecto.")
    require(mapping.notna().all().all() and mapping[ID].is_unique
            and set(mapping[ID]) == set(cohort_ids), "El mapa de sedes debe cubrir toda la cartera una sola vez.")
    require(mapping["ID_SEDE"].str.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}").all()
            and mapping["ID_SEDE"].nunique() == 10, "Se requieren diez sedes con identificadores válidos.")
    return cohort_ids.map(mapping.set_index(ID)["ID_SEDE"])


def run(data_dir, config_dir, output_dir, *, expected_rows=COHORT_SIZE, require_branches=False):
    missing = [name for name in INPUTS if not (data_dir / name).is_file()]
    require(not missing, "Falta cargar: " + ", ".join(missing))
    verify_model_config(config_dir)
    screen, v7, frozen, autonomous, ebm = (read_json(config_dir / name) for name in CONFIGS)
    require(version("interpret-core") == ebm["ebm_version"], "La versión del motor EBM no coincide con el experimento.")
    template = data_dir / "plantilla_envio_reto3.csv"
    mapping = data_dir / "mapa_lotes_reto3.csv"

    print("Validando datos y calendario.", flush=True)
    train, test, fields, labels = load_competition(data_dir, frozen["competition"])
    require(not (set(fields) & RESERVED), "El diseño incluye metadatos reservados.")
    months = train[DATE].dt.strftime("%Y-%m")
    require(sorted(months.unique()) == REFERENCE_MONTHS, "El histórico debe incluir los cortes de mayo a agosto de 2025.")
    require(train.groupby(months)[Y].nunique().eq(2).all(), "Cada corte histórico necesita casos de ambas clases.")
    require(test[DATE].dt.strftime("%Y-%m-%d").eq(COHORT_AS_OF).all(), "La cartera debe usar el corte del 30 de septiembre de 2025.")
    require(len(test) == expected_rows, f"La cartera debe contener exactamente {expected_rows} filas.")
    branch_path = data_dir / BRANCH_FILE
    require(not require_branches or branch_path.is_file(), "Falta el mapa de sedes.")
    branches = branch_assignments(branch_path, test[ID]) if branch_path.is_file() else None
    sheet = pd.read_csv(template, dtype={LOT: "string"})
    require(sheet[LOT].tolist() == [f"L{n:02d}" for n in range(1, 21)], "La plantilla debe incluir L01 a L20 en orden.")

    print("Ajustando el modelo EBM + RFF en SageMaker.", flush=True)
    bundle = fit(train, fields, v7, autonomous["views"], ebm, frozen["seed"])
    report_dir = output_dir / "report"
    model_dir = output_dir / "model"
    report_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    model_path = model_dir / "model.joblib"
    require(not model_path.exists() and not (report_dir / "portfolio.json").exists(), "La ruta de salida ya contiene una corrida.")
    joblib.dump(bundle, model_path, compress=3)
    del bundle

    print("Estimando la demanda de la cohorte completa.", flush=True)
    forecasts, diagnostic = infer(joblib.load(model_path), test, screen)
    scores = forecasts[MODEL]
    require(np.isfinite(scores).all() and np.all((scores >= 0) & (scores <= 1)), "El modelo emitió puntuaciones inválidas.")
    values = counts(scores, labels, sheet[LOT])
    submission = report_dir / "submission.csv"
    sheet.assign(**{VALUE: values}).to_csv(submission, index=False, mode="x", lineterminator="\n")
    validate_csv(submission, template, mapping)
    if branches is not None:
        branch_ids, site_ids = np.unique(branches.to_numpy(dtype=str), return_inverse=True)
        assigned = np.bincount(site_ids)
        expected = counts(scores, site_ids, branch_ids)
        require(expected.sum() == values.sum(), "El total por sede no coincide con el total por lote.")
        pd.DataFrame({"ID_SEDE": branch_ids, "CLIENTES_ASIGNADOS": assigned, "TOTAL_ESTIMADO": expected}).to_csv(
            report_dir / "demanda_por_sede.csv", index=False, mode="x", lineterminator="\n",
        )
    write_json(report_dir / "drift.json", {
        "reference_rows": len(train),
        "cohort_rows": len(test),
        "guard_weight": float(diagnostic["quality"]),
        "features": feature_drift(train, test, fields),
    })
    write_json(report_dir / "manifest.json", {
        "model": MODEL,
        "model_version": MODEL_VERSION,
        "history": REFERENCE_MONTHS,
        "cohort_as_of": COHORT_AS_OF,
        "inputs": {name: sha(data_dir / name) for name in (*INPUTS, *((BRANCH_FILE,) if branches is not None else ()))},
        "config": {name: sha(config_dir / name) for name in (*CONFIGS, SELECTION)},
        "model_sha256": sha(model_path),
        "submission_sha256": sha(submission),
        "interpret_core": version("interpret-core"),
    })
    portfolio = {
        "cohort_size": len(test),
        "expected_count": int(values.sum()),
        "as_of": f"{COHORT_AS_OF}T00:00:00Z",
        "model_version": MODEL_VERSION,
    }
    write_json(report_dir / "portfolio.json", portfolio)
    return portfolio


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-dir", type=Path, default=Path("/opt/ml/processing/input/data"))
    parser.add_argument("--output-dir", type=Path, default=Path("/opt/ml/processing/output"))
    parser.add_argument("--config-dir", type=Path, default=Path(__file__).resolve().parent / "configs")
    parser.add_argument("--require-branches", action="store_true")
    args = parser.parse_args()
    try:
        run(args.input_dir, args.config_dir, args.output_dir, require_branches=args.require_branches)
    except Exception as error:
        raise SystemExit(f"El procesamiento falló ({type(error).__name__}). Verifica el contrato privado de los insumos.") from None
    print("Procesamiento completo. Resultados escritos en el destino privado.", flush=True)


if __name__ == "__main__":
    main()
