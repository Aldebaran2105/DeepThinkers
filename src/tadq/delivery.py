"""Local TADQ v6 fitting and export. IDs enter only the final join."""
import csv
from collections import Counter

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .data import CATS, DATE, ID, LOT, RESERVED, VALUE, Y, require
from .evaluation import aggregate, round_counts
from .models import prepare
from .research.regime import fit_shared


def design(fields):
    return ColumnTransformer([
        ('num', make_pipeline(SimpleImputer(strategy='median', add_indicator=True,
                                            keep_empty_features=True), StandardScaler()),
         [c for c in fields if c not in CATS]),
        ('cat', OneHotEncoder(handle_unknown='ignore'), list(CATS)),
    ])


def fit_v6(train, fields, cfg):
    require(not (set(fields) & RESERVED), 'Metadatos prohibidos en el diseño')
    x = prepare(train[list(fields)], CATS, 'logistic')
    prep = design(fields)
    codes, months = pd.factorize(train[DATE], sort=True)
    beta, offsets = fit_shared(prep.fit_transform(x), train[Y].to_numpy(), codes, cfg['C'], cfg['max_iter'])
    return dict(fields=tuple(fields), prep=prep, beta=beta, offsets=offsets,
                median=float(train.groupby(DATE)[Y].mean().median()),
                months=[str(d.date()) for d in months])


def scores(bundle, frame, method):
    if method == 'median':
        return np.full(len(frame), bundle['median'])
    require(method == 'v6', 'Modelo no reconocido')
    x = prepare(frame[list(bundle['fields'])], CATS, 'logistic')
    return expit(bundle['prep'].transform(x) @ bundle['beta'] + np.median(bundle['offsets']))


def counts(p, labels, lot_ids):
    # Canonical ID tie-break, independent of template ordering.
    order = np.argsort(np.asarray(lot_ids, dtype=str), kind='stable')
    n = len(order)
    raw = aggregate(p, labels, n)
    sizes = np.bincount(labels, minlength=n)
    integers = np.empty(n, dtype=int)
    integers[order] = round_counts(raw[order], sizes[order])
    return integers


def validate_csv(path, template, mapping):
    def read(p):
        with p.open(encoding='utf-8-sig', newline='') as f:
            return list(csv.reader(f))

    output, expected, mapped = read(path), read(template), read(mapping)
    require(output and output[0] == expected[0] == [LOT, VALUE] and mapped[0] == [ID, LOT],
            'Encabezado inválido')
    require(all(len(row) == 2 for row in output[1:] + expected[1:] + mapped[1:]), 'Fila inválida')
    limits = Counter(row[1] for row in mapped[1:])
    official = [r[0] for r in expected[1:]]
    require(len(official) == len(set(official)) and set(official) == set(limits) and
            [r[0] for r in output[1:]] == official, 'Lotes omitidos, repetidos o desordenados')
    require(len({r[0] for r in mapped[1:]}) == len(mapped)-1, 'Registros duplicados en mapa')
    for lot, value in output[1:]:
        require(value.isascii() and value.isdecimal() and int(value) <= limits[lot],
                f'Conteo inválido para {lot}')
