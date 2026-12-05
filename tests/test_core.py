import json
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tadq.data import DATE, ID, LOT, VALUE, Y, lots_for, read_frame
from tadq.evaluation import aggregate, historical, metrics, partitions, reconcile, round_counts, splits
from tadq.models import fit_model, inputs, predict, safe_ratio


def test_temporal_splits_and_embargo():
    dates = pd.Series(pd.to_datetime(['2025-05-31', '2025-06-30', '2025-07-31', '2025-08-31']))
    for protocol, start in [('rolling', 6), ('embargo', 7)]:
        folds = list(splits(dates, protocol))
        assert int(folds[0][0][-2:]) == start
        for _, t, v in folds:
            assert dates[t].max() < dates[v].min()
            assert not (t & v).any()
    assert len(list(splits(dates, 'lomo'))) == 4


def test_parts_and_metrics():
    y = np.array([1, 1, 0, 0, 1])
    f = list(partitions(len(y), 2, [9]))
    assert sorted(np.bincount(f[0][1])) == [2, 3]
    assert np.array_equal(f[0][1], next(partitions(len(y), 2, [9]))[1])
    assert metrics(y, y.astype(float), f, 2)['mae'] == 0
    m = metrics(y, np.zeros(len(y)), f, 2)
    assert m['mae'] == m['mae_lower_bound'] == 1.5


@pytest.mark.parametrize('rate,w', product([0, 1e-10, 0.2, 1-1e-10, 1], [0, 0.5, 1]))
def test_reconciliation(rate, w):
    p = reconcile([0, 1e-30, .3, 1], rate, w)
    assert p.mean() == pytest.approx(rate, abs=1e-12)
    assert ((0 <= p) & (p <= 1)).all()
    counts = aggregate(p, np.array([0, 0, 0, 1]), 2)
    rounded = round_counts(counts, np.array([3, 1]))
    assert rounded.sum() == round(rate * 4)
    assert (rounded <= [3, 1]).all()


def test_map_and_order():
    frame = pd.DataFrame({ID: ['b', 'a', 'c']})
    m = pd.DataFrame({ID: ['a', 'b', 'c'], LOT: ['x', 'z', 'x']})
    t = pd.DataFrame({LOT: ['z', 'x'], VALUE: [0, 0]})
    assert lots_for(frame, m, t).tolist() == [0, 1, 1]
    with pytest.raises(ValueError, match='mapa'):
        lots_for(frame, m.iloc[:2], t)


def test_read_and_target_domain(tmp_path):
    f = tmp_path / 'tiny.csv'
    f.write_text(f'{ID},{DATE},{Y},x\na,2025-01-31,0,NA\nb,2025-02-28,1,9\n')
    frame = read_frame(f, ['x'], [], True)
    assert frame.x.isna().sum() == 1
    assert historical(frame, .5)['recency'] == pytest.approx(2/3)
    with pytest.raises(ValueError, match='Esquema'):
        read_frame(f, ['x'], [], False)
    f.write_text(f'{ID},{DATE},{Y},x\na,2025-01-31,2,2\n')
    with pytest.raises(ValueError, match='TARGET'):
        read_frame(f, ['x'], [], True)


def test_safe_ratio_and_reserved():
    r = safe_ratio(pd.Series([10., 4., 6.]), pd.Series([2., 0., -2.]))
    assert r.iloc[0] == 5 and r.iloc[1:].isna().all()
    with pytest.raises(ValueError, match='reservada'):
        inputs(pd.DataFrame({Y: [1]}), [Y])


@pytest.mark.parametrize('name', ['logistic', 'catboost', 'lightgbm'])
def test_unknown_category(name):
    cfg = json.loads(Path('configs/frozen.json').read_text())
    x = pd.DataFrame({'x': range(40), 'cat': ['a', 'b'] * 20})
    y = np.tile([0, 1], 20)
    model, vocab = fit_model(name, x, y, ['cat'], cfg)
    new = pd.DataFrame({'x': [np.nan, 7], 'cat': ['unseen', None]})
    p = predict(model, vocab, name, new, ['cat'])
    assert ((0 <= p) & (p <= 1)).all()
