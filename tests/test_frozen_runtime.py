import csv
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import shutil

import numpy as np
import pandas as pd
import pytest

from tadq.data import CATS, DATE, ID, LOT, RESERVED, VALUE, Y


ROOT = Path(__file__).resolve().parents[1]


def test_sagemaker_frozen_cohort(tmp_path):
    try:
        ebm_version = version("interpret-core")
    except PackageNotFoundError:
        pytest.skip("El runtime congelado requiere interpret-core 0.7.6.")
    if ebm_version != "0.7.6":
        pytest.skip("Instala las dependencias fijadas de SageMaker.")
    from infra.ml.frozen_runtime import BRANCH_FILE, COHORT_SIZE, run

    source = tmp_path / "data"
    source.mkdir()
    dictionary = source / "diccionario.xlsx"
    shutil.copyfile(ROOT / "datos" / dictionary.name, dictionary)
    template = source / "plantilla_envio_reto3.csv"
    shutil.copyfile(ROOT / "datos" / template.name, template)
    fields = pd.read_excel(dictionary, sheet_name="Diccionario", skiprows=5)["Variable"]
    rng = np.random.default_rng(2406)
    rows_per_month = 1000
    history = 4 * rows_per_month
    values = {}
    for field in fields:
        if field in RESERVED:
            continue
        if field in CATS:
            values[field] = rng.choice(["A", "B", "C", "D"], size=history)
        else:
            values[field] = rng.lognormal(mean=4, sigma=0.8, size=history)
    train = pd.DataFrame(values).assign(**{
        ID: [f"history-{index}" for index in range(history)],
        DATE: np.repeat(["2025-05-31", "2025-06-30", "2025-07-31", "2025-08-31"], rows_per_month),
        Y: rng.binomial(1, 0.18, size=history),
    })
    train.to_csv(source / "entrenamiento.csv", index=False)
    test = train.drop(columns=Y).sample(n=COHORT_SIZE, replace=True, random_state=2026).assign(**{
        ID: [f"cohort-{index}" for index in range(COHORT_SIZE)],
        DATE: "2025-09-30",
    })
    test.to_csv(source / "prueba.csv", index=False)
    lot_ids = [f"L{index:02d}" for index in range(1, 21)]
    mapping = pd.DataFrame({
        ID: test[ID].to_numpy(), LOT: np.repeat(lot_ids, [3413] * 8 + [3412] * 12),
    })
    mapping.to_csv(source / "mapa_lotes_reto3.csv", index=False)
    branch_ids = sorted("mi si su ln lm pb sm jm co at".split())
    pd.DataFrame({
        ID: test[ID],
        "ID_SEDE": np.resize(branch_ids, COHORT_SIZE),
    }).iloc[::-1].to_csv(source / BRANCH_FILE, index=False)

    output = tmp_path / "output"
    portfolio = run(source, ROOT / "configs", output, require_branches=True)

    assert set(portfolio) == {"cohort_size", "expected_count", "as_of", "model_version"}
    assert portfolio["cohort_size"] == COHORT_SIZE
    with (output / "report/submission.csv").open(newline="") as handle:
        submission = list(csv.DictReader(handle))
    assert [row[LOT] for row in submission] == lot_ids
    assert portfolio["expected_count"] == sum(int(row[VALUE]) for row in submission)
    branches = pd.read_csv(output / "report/demanda_por_sede.csv")
    assert branches["ID_SEDE"].tolist() == branch_ids
    assert branches["CLIENTES_ASIGNADOS"].sum() == COHORT_SIZE
    assert branches[VALUE].sum() == portfolio["expected_count"]
    assert (output / "model/model.joblib").stat().st_size > 0
    drift = json.loads((output / "report/drift.json").read_text(encoding="utf-8"))
    assert drift["guard_weight"] > 0
    assert drift["cohort_rows"] == COHORT_SIZE
    assert set(drift["features"]) == set(fields) - RESERVED
