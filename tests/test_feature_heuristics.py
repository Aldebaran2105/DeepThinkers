import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip('lightgbm')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from feature_heuristics import CARD, VARS, augment, fit_reference, ratio, relative


def test_reference_rank_ties_and_degenerate_scale():
    r = [(np.array([0., 0., 2., 4.]), 1., 2.)]
    np.testing.assert_allclose(relative(np.array([0., 2., 5., np.nan]), r, 'rank'),
                               [.25, .625, 1., np.nan])
    assert np.isnan(relative(np.array([1.]), [(np.ones(4), 1., 0.)], 'iqr')).all()


def test_ratio_rejects_invalid_denominator_and_inconsistent_subset():
    np.testing.assert_allclose(ratio(np.array([0., 4., 3., np.nan, -1.]),
                                    np.array([4., 2., 0., 2., 4.]), subset=True),
                               [0., np.nan, np.nan, np.nan, np.nan])


def test_source_only_mapping_is_invariant_to_destination_rows_and_order():
    n = 2400
    train = pd.DataFrame({c: np.arange(n, dtype=float) for c in VARS})
    train[CARD] = np.tile([0., 2.], n//2)
    ref = fit_reference(train, np.repeat(['a', 'b'], n//2))
    dst = train.iloc[[0, 1, 2, n-1]].copy()
    dst.loc[1, CARD] = np.nan
    full = augment(dst, ref, 'b')
    pd.testing.assert_frame_equal(full.loc[[1, 0]], augment(dst.loc[[1, 0]], ref, 'b'))
    pd.testing.assert_frame_equal(full[list(train)], dst)
    assert full.loc[0, CARD+'__zero'] == 1 and full.loc[0, CARD+'__missing'] == 0
    assert full.loc[1, CARD+'__zero'] == 0 and full.loc[1, CARD+'__missing'] == 1
    assert np.isnan(full.loc[0, CARD+'__positive_pct'])
