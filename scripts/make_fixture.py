"""Genera CSV sinteticos que cumplen el contrato de data.py (solo para smoke test).

No son datos reales. Escribe entrenamiento.csv, prueba.csv y mapa_lotes_reto3.csv
en --data; usa el diccionario.xlsx y la plantilla ya presentes en esa carpeta.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from tadq.data import CATS, DATE, ID, LOT, RESERVED, Y

TRAIN_MONTHS = ("2025-05-31", "2025-06-30", "2025-07-31", "2025-08-31")
TEST_MONTH = "2025-09-30"
LOTS = tuple(f"L{i:02d}" for i in range(1, 21))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path, default=Path("datos"))
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--rows", type=int, default=3000, help="filas por mes de entrenamiento")
    ap.add_argument("--lot-size", type=int, default=3412)
    args = ap.parse_args()

    book = pd.read_excel(args.data / "diccionario.xlsx", sheet_name="Diccionario", skiprows=5)
    features = [str(v).strip() for v in book["Variable"] if str(v).strip() not in RESERVED]
    rng = np.random.default_rng(args.seed)
    cats = [c for c in CATS if c in features]

    def frame(n, date, labeled):
        prefix = date.replace("-", "")
        data = {ID: [f"{prefix}-{i:06d}" for i in range(n)], DATE: [date] * n}
        for c in features:
            if c in cats:
                data[c] = rng.choice(["A", "B", "C", "D"], size=n)
            else:
                scale = float(10 ** rng.integers(0, 5))
                values = rng.normal(scale, 0.3 * scale, size=n)
                values[rng.random(n) < 0.03] = np.nan
                data[c] = np.round(values, 4)
        if labeled:
            data[Y] = rng.binomial(1, 0.18, size=n)
        return pd.DataFrame(data)

    train = pd.concat([frame(args.rows, m, True) for m in TRAIN_MONTHS], ignore_index=True)
    n_test = len(LOTS) * args.lot_size
    test = frame(n_test, TEST_MONTH, False)

    train.to_csv(args.data / "entrenamiento.csv", index=False)
    test.to_csv(args.data / "prueba.csv", index=False)
    lots = np.repeat(list(LOTS), args.lot_size)
    pd.DataFrame({ID: test[ID].to_numpy(), LOT: lots}).to_csv(
        args.data / "mapa_lotes_reto3.csv", index=False
    )
    print(f"{len(features)} features | train {len(train)} | test {len(test)} | lots {len(LOTS)}")


if __name__ == "__main__":
    main()
