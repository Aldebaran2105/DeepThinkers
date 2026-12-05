"""Historical archive-only integer minimax risk with bounded model-family weights."""
import argparse
from datetime import datetime, timedelta, timezone
from hashlib import file_digest
from itertools import combinations
import json
import os
from pathlib import Path
import sys

for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
             'BLIS_NUM_THREADS', 'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
    os.environ[name] = '1'
sys.dont_write_bytecode = True

import numpy as np
import pandas as pd
from scipy.special import logsumexp
from scipy.stats import hypergeom
from threadpoolctl import threadpool_info, threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from tadq.evaluation import aggregate, partitions, round_counts


OUT = ROOT / 'experiments/ensfinal/d'
RATES = ROOT / 'experiments/final_predictive_attack/panel/folds.csv'
BASELINE = ROOT / 'experiments/ultimate_final/c/lot_scores.csv'
DATA = ROOT / 'datos/entrenamiento.csv'
RESEARCH = ROOT / 'configs/final_predictive_attack/research.json'
RATES_LINEAGE = ROOT / 'experiments/final_predictive_attack/summary/manifest.json'
REF_LINEAGE = BASELINE.with_name('manifest.json')
STOP = datetime(2026, 12, 4, 17, 10, tzinfo=timezone(timedelta(hours=-5)))
FOLDS = [('rolling', f'2025-0{i}') for i in (6, 7, 8)] + [('embargo', f'2025-0{i}') for i in (7, 8)]
K = 20
FAMILIES = ('ebm_cap', 'seg_cap', 'global_elsa_robust_cap', 'v7')
STRESSES = ('mask6_exact', 'mcar10', 'low_demand', 'top_shock', 'shock_intercept')
ROW_SCORED = ('observed', 'mask6_exact', 'mcar10')
RADII = {'uniform_bayes': 0., 'dro_half': .5, 'dro_one': 1., 'minimax': None}


def sha(path):
    with path.open('rb') as f:
        return file_digest(f, 'sha256').hexdigest()


def census_allocations(sizes):
    """Enumerate all integer population totals, with exact-integer Hamilton arithmetic."""
    n = int(sizes.sum())
    base, remainders = np.divmod(np.arange(n + 1)[:, None] * sizes, n)
    missing = np.arange(n + 1) - base.sum(axis=1)
    rank = np.argsort(np.argsort(-remainders, axis=1, kind='stable'), axis=1, kind='stable')
    return base + (rank < missing[:, None])


def expected_loss_curve(n, total, size):
    """E|a-Y| for every integer a via distribution CDF first differences."""
    x = np.arange(size + 1)
    log_p = hypergeom.logpmf(x, n, int(total), size)
    p = np.exp(log_p - logsumexp(log_p))
    first_diff = 2 * p.cumsum()[:-1] - 1
    return np.r_[size * total / n, size * total / n + first_diff.cumsum()]


def risk_table(n, totals, sizes, allocation):
    out = np.zeros((len(allocation), len(totals)))
    for size in np.unique(sizes):
        loc = sizes == size
        base = allocation[:, loc].min(axis=1)
        offset = allocation[:, loc].sum(axis=1) - loc.sum() * base
        for j, truth in enumerate(totals):
            curve = expected_loss_curve(n, truth, int(size))
            out[:, j] += (loc.sum() - offset) * curve[base] + offset * curve[np.minimum(base + 1, size)]
    return out / len(sizes)


def robust_risk(loss, radius):
    if radius is None:
        return loss.max(axis=-1)
    # Four models: box-simplex optimum moves r/m from both smallest to both largest risks.
    assert loss.shape[-1] == 4 and 0 <= radius <= 1
    s = np.sort(loss, axis=-1)
    return ((1 - radius) * s[..., :2].sum(axis=-1) + (1 + radius) * s[..., 2:].sum(axis=-1)) / 4


def choose(loss, anchor):
    best = np.flatnonzero(loss <= loss.min() + 1e-9)
    return int(best[np.lexsort((best, abs(best - anchor)))[0]])


def validate_numerics():
    n = 11
    s = np.array([3, 2, 3, 3])
    a = census_allocations(s)
    for k, c in enumerate(a):
        np.testing.assert_array_equal(c, round_counts(k / n * s, s))
    true_totals = [0, 3, 7, n]
    r = risk_table(n, true_totals, s, a)
    for j, t in enumerate(true_totals):
        draw = np.array([np.isin(range(n), v) for v in combinations(range(n), t)])
        counts = np.stack([arr.sum(axis=1) for arr in np.split(draw, np.cumsum(s)[:-1], axis=1)], axis=1)
        for k, c in enumerate(a):
            assert abs(np.mean(abs(counts - c)) - r[k, j]) < 1e-12
    for radius in (0., .5, 1.):
        vertices = np.array([[(1+radius if j in high else 1-radius)/4 for j in range(4)]
                             for high in combinations(range(4), 2)])
        np.testing.assert_allclose(robust_risk(r, radius), (r @ vertices.T).max(axis=1), rtol=0, atol=1e-12)


def run(out):
    start = datetime.now(STOP.tzinfo)
    if start >= STOP:
        raise SystemExit('No historical scoring starts at/after 17:10 Lima')
    out.mkdir(exist_ok=False)
    validate_numerics()
    hashes = {str(p.relative_to(ROOT)).replace('\\', '/'): sha(p) for p in (
        RATES, BASELINE, DATA, RESEARCH, RATES_LINEAGE, REF_LINEAGE, Path(__file__).resolve(),
        OUT / 'design.md', ROOT / 'src/tadq/evaluation.py')}
    for prov, must_match in ((RATES_LINEAGE, (RATES, RESEARCH)),
                             (REF_LINEAGE, (DATA, ROOT / 'src/tadq/evaluation.py', RESEARCH))):
        expected = json.loads(prov.read_text())
        expected = expected.get('sha256', expected)
        for p in must_match:
            name = p.relative_to(ROOT).as_posix()
            assert hashes[name] == expected[name], name
    config = json.loads(RESEARCH.read_text())
    assert (config['seed_start'], config['partitions']) == (81927, 128)
    seeds = range(config['seed_start'], config['seed_start'] + config['partitions'])
    panel = pd.read_csv(RATES).set_index(['protocol', 'month', 'scenario', 'method'], verify_integrity=True).sort_index()
    ref = (pd.read_csv(BASELINE).query("panel == 'historical14' and mode == 'operational' and method == 'ebm_cap'")
           .set_index(['protocol', 'month', 'seed'], verify_integrity=True).sort_index())
    assert set(ref.index) == {(p, m, s) for p, m in FOLDS for s in seeds}
    data = pd.read_csv(DATA, usecols=['FECHA', 'TARGET'], dtype={'FECHA': 'string', 'TARGET': 'int8'})
    months = data['FECHA'].str.slice(stop=7)
    assert tuple(sorted(months.unique())) == tuple(f'2025-0{i}' for i in (5, 6, 7, 8))
    assert data.TARGET.isin([0, 1]).all()

    folds, paired = [], []
    for protocol, month in FOLDS:
        y = data.loc[months == month, 'TARGET'].to_numpy()
        n = len(y)
        sizes = np.bincount(np.arange(n) % K, minlength=K)
        allocations = census_allocations(sizes)
        assert (allocations.sum(axis=1) == np.arange(n + 1)).all()
        assert ((allocations >= 0) & (allocations <= sizes)).all()
        truth14 = []
        for seed, lot, order in partitions(n, K, seeds):
            np.testing.assert_array_equal(np.bincount(lot, minlength=K), sizes)
            truth14.append((seed, order[:14], aggregate(y, lot, K)))
        baseline = ref.loc[(protocol, month)]
        for scenario in ('observed', *STRESSES) if protocol == 'rolling' else ('observed',):
            scored = scenario in ROW_SCORED
            archive = panel.loc[(protocol, month, scenario)]
            ref_mae = archive.loc['ebm_cap', 'mae14']
            t = int(np.rint(archive.loc['ebm_cap', 'actual'] * n))
            np.testing.assert_allclose(archive.actual, t / n, atol=1e-14, rtol=0)
            if scored:
                assert y.sum() == t
            actual_risk = risk_table(n, [t], sizes, allocations).ravel()
            for bank, family_names in [('guarded', FAMILIES), ('v6_substitution', FAMILIES[:3] + ('v6',))]:
                totals = np.rint(archive.loc[list(family_names), 'rate'].to_numpy() * n).astype(int)
                if scenario == 'observed':
                    assert (baseline.predicted_total == totals[0]).all() and (baseline.actual_total == t).all()
                    assert abs(baseline.mae14.mean() - ref_mae) < 1e-12
                loss = risk_table(n, totals, sizes, allocations)
                anchor = int(totals[0])
                fixed_total = int(np.rint(np.mean(archive.loc[list(family_names), 'rate']) * n))
                decisions = {'champion_macro': anchor, 'mean_family_total': fixed_total}
                decisions.update({k: choose(robust_risk(loss, r), anchor) for k, r in RADII.items()})
                assert (robust_risk(loss[decisions['dro_half']], .5) <=
                        min(robust_risk(loss[k], .5) for k in decisions.values()) + 1e-9)
                identifiers = dict(protocol=protocol, month=month, scenario=scenario, bank=bank)
                for method, k in decisions.items():
                    c = allocations[k]
                    scores14 = []
                    if scored:
                        for seed, subset, actual in truth14:
                            e = abs(c - actual)
                            scores14.append(e[subset].mean())
                            paired.append(dict(identifiers, method=method, seed=seed, mae14=scores14[-1],
                                               mae20=e.mean(), total=k))
                    folds.append(dict(identifiers, method=method, total=k, total_true=t,
                                      family_totals=';'.join(map(str, totals)), bank_span_per_lot=np.ptp(totals) / K,
                                      truth_outside_family_hull_per_lot=max(0, t - totals.max(), totals.min() - t) / K,
                                      model_expected_uniform=robust_risk(loss[k], 0.),
                                      model_expected_dro_half=robust_risk(loss[k], .5),
                                      model_expected_dro_one=robust_risk(loss[k], 1.),
                                      model_expected_minimax=robust_risk(loss[k], None),
                                      truth_conditional_random_partition_mae14=actual_risk[k],
                                      realized_mae14=np.mean(scores14) if scored else np.nan,
                                      n_paired=len(scores14), full_champion_archived_mae14=ref_mae))
        print(protocol, month, flush=True)

    f = pd.DataFrame(folds)
    p = pd.DataFrame(paired)
    keys = ['protocol', 'month', 'scenario', 'bank', 'seed']
    assert len(f) == (5 + 3 * len(STRESSES)) * 2 * (2 + len(RADII))
    assert len(p) == (5 + 3 * (len(ROW_SCORED) - 1)) * 2 * (2 + len(RADII)) * len(seeds)
    assert not p.duplicated([*keys, 'method']).any()
    for comparator in ('champion_macro', 'uniform_bayes'):
        reference = p[p.method == comparator].set_index(keys).mae14
        d = reference.reindex(pd.MultiIndex.from_frame(p[keys])).to_numpy()
        assert np.isfinite(d).all()
        p[f'delta_vs_{comparator}'] = p.mae14 - d
    f.to_csv(out / 'folds.csv', index=False)
    p.to_csv(out / 'paired.csv', index=False)
    metrics = ['model_expected_uniform', 'model_expected_dro_half',
               'truth_conditional_random_partition_mae14', 'realized_mae14', 'full_champion_archived_mae14']
    groups = ['scenario', 'bank', 'method']
    normal = f[(f.protocol == 'rolling') & (f.month != '2025-07')]
    summary = pd.concat([f.groupby(['protocol', *groups])[metrics].mean().reset_index(),
                         normal.groupby(groups)[metrics].mean().reset_index().assign(protocol='normal')])
    summary.to_csv(out / 'summary.csv', index=False)
    (out / 'manifest.json').write_text(json.dumps(dict(start_lima=start.isoformat(),
        end_lima=datetime.now(STOP.tzinfo).isoformat(), families=FAMILIES, seeds=list(seeds), pools=threadpool_info(),
        new_fits=0, self_checks=['small_population_exhaustive', 'weights_vertex_enumeration'],
        probabilities='design box only; no empirical regime probabilities', sha256=hashes), indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', default='run')
    run_name = parser.parse_args().run
    assert Path(run_name).name == run_name and run_name not in ('', '.', '..')
    with threadpool_limits(limits=1):
        run(OUT / run_name)
