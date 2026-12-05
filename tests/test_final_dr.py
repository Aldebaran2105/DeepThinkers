import numpy as np
import pandas as pd
import pytest

from tadq.data import CATS, DATE, Y
from tadq.research.final_dr import balance_stats, crossfit, entropy_tilt, synthetic_controls


def test_exact_controls():
    results = {row['scenario']: row for row in synthetic_controls()}
    assert len(results) == 6
    assert all(row['pass_control'] for row in results.values())
    assert results['ratio_only_correct']['pcc'] == pytest.approx(.15)
    assert results['ratio_only_correct']['dr_density_ratio'] == pytest.approx(.40)
    assert results['outcome_only_correct']['density_ratio'] == pytest.approx(.18)
    assert results['outcome_only_correct']['dr_density_ratio'] == pytest.approx(.40)
    assert results['both_wrong']['dr_error'] == pytest.approx(-.22)
    assert results['concept_shift']['dr_error'] == pytest.approx(-.08)


def test_entropy_tilt_reduces_held_out_moment_gap():
    xs = np.repeat([0., 1.], [80, 20])[:, None]
    xt = np.repeat([0., 1.], [25, 75])[:, None]
    beta, normalizer = entropy_tilt(xs, xt, ridge=.001)
    assert np.exp(xs @ beta - normalizer).mean() == pytest.approx(1.)
    vs = np.repeat([0., 1.], [804, 196])[:, None]
    vt = np.repeat([0., 1.], [253, 747])[:, None]
    w = np.exp(vs @ beta - normalizer)
    before = balance_stats(vs, vt, np.ones(len(vs)))
    after = balance_stats(vs, vt, w)
    assert after['mean_abs_smd'] < before['mean_abs_smd'] / 50
    assert 0 < after['ess'] < len(vs)


def test_crossfit_partition_coverage_and_no_target_labels():
    rng = np.random.default_rng(27)
    s = pd.DataFrame({'x': rng.normal(size=500), DATE: pd.Timestamp('2025-05-31')})
    t = pd.DataFrame({'x': rng.normal(.5, size=250)})
    s[Y] = (rng.random(len(s)) < np.where(s.x > 0, .65, .15)).astype(int)
    for cat in CATS:
        s[cat] = t[cat] = 'category'
    fields = ('x', *CATS)
    cfg = dict(winsor=[.005, .995], log_fields=[], interactions=[['x', 'x']])
    with pytest.raises(ValueError, match='solo acepta covariables'):
        crossfit(s, t.assign(TARGET=0), fields, cfg, 2026)
    pred, rates, info = crossfit(s, t, fields, cfg, 2026)
    assert len(pred) == len(t)
    assert rates['pcc'] == pytest.approx(pred.mean())
    checks = [row for row in info if row['method'] == 'density_ratio']
    assert [row['inner_fold'] for row in checks] == [1, 2, 3, 4, 5]
    assert sum(row['source_n'] for row in checks) == len(s)
    assert sum(row['target_n'] for row in checks) == len(t)
