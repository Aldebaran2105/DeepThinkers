"""Worker A: supervised quantification from synthetic bags, historical screen only."""
import os

THREAD_ENV = ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS',
              'BLIS_NUM_THREADS', 'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS')
for name in THREAD_ENV:
    os.environ[name] = '1'

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd
import sklearn
from scipy.special import expit
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.kernel_ridge import KernelRidge
from sklearn.linear_model import Ridge
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from competitive import load
from tadq.data import DATE, Y, sha
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits
from tadq.research.regime import fit_shared
from tadq.research.v7 import fit_design, fit_models, infer, matrix


DEST = Path('experiments/ultimate_final/a')
DATA = Path('datos')
CONFIGS = tuple(map(Path, ('configs/frozen.json', 'configs/v7.json',
                          'configs/final_competitive_research/screen.json',
                          'configs/final_predictive_attack/research.json')))
ARCHIVE = Path('experiments/autonomous_final_loop/integer/integer.csv')
ATTACK = Path('experiments/final_predictive_attack/panel/folds.csv')
FOLDS = {('rolling', '2025-06'), ('rolling', '2025-07'), ('rolling', '2025-08'),
         ('embargo', '2025-07'), ('embargo', '2025-08')}
SYNTH_SEEDS = (2026, 2027, 2028)
TEST_SEED = 61025
N_BAGS = 768
SCORE_BINS = 12
GROUPS = 3
CELLS = GROUPS * SCORE_BINS
RATE_BOUNDS = (.07, .37)
BAG_SIZES = (8192, 32768, 65536)
GENERATORS = ('prior', 'composition')
LIMA = timezone(timedelta(hours=-5))
TRAIN_STOP = datetime(2026, 12, 4, 17, tzinfo=LIMA)


def before_fit():
    if datetime.now(LIMA) >= TRAIN_STOP:
        raise SystemExit('Worker A: no new training at or after 17:00 Lima')


def encode(frame, score, cuts):
    card = frame['MTOUSO_TARJETA_RCC'].to_numpy()
    group = np.where(np.isnan(card), 2, card > 0).astype(int)
    return group * SCORE_BINS + np.searchsorted(cuts, score, side='right')


def bag_features(hist):
    """Unconditional histogram and within-card-status score distribution."""
    a = np.atleast_2d(hist).reshape(-1, GROUPS, SCORE_BINS)
    total = a.sum(axis=2, keepdims=True)
    return np.column_stack((a.sum(axis=1) / total.sum(axis=1),
                            (a / np.maximum(total, 1)).reshape(-1, CELLS),
                            total[:, :, 0] / total.sum(axis=1)))


def source_grid(code, month, label, ix):
    d = np.bincount((month[ix] * 2 + label[ix]) * CELLS + code[ix],
                    minlength=(month.max() + 1) * 2 * CELLS)
    a = d.reshape(-1, 2, CELLS)
    return a / a.sum(axis=2, keepdims=True)


def simulate(pool, generator, seed, count):
    """Draw exact labeled bootstrap counts on joint score x card cells.

    The prevalence draw is independent of the mixture, reweighting and size draws.
    The withheld tilt world changes P(score | y, card) and is never fitted.
    """
    rng = np.random.default_rng(seed)
    n = rng.choice(BAG_SIZES, count)
    positives = np.rint(rng.uniform(*RATE_BOUNDS, count) * n).astype(int)
    hist = np.zeros((count, CELLS), dtype=int)
    for i in range(count):
        if generator == 'prior':
            density = pool[rng.integers(len(pool))].copy()
        else:
            w = rng.dirichlet(np.ones(len(pool)) * .7, size=2)
            density = np.einsum('ym,myk->yk', w, pool)
            density *= np.repeat(np.exp(rng.uniform(-.65, .65, GROUPS)), SCORE_BINS)
            if generator == 'score_tilt':
                # Same-direction tilt across both classes can mimic prevalence change.
                density *= np.exp(rng.choice([-1., 1.]) * np.tile(
                    np.linspace(-.35, .35, SCORE_BINS), GROUPS))
            density /= density.sum(axis=1, keepdims=True)
        hist[i] = (rng.multinomial(n[i] - positives[i], density[0]) +
                   rng.multinomial(positives[i], density[1]))
    if not np.array_equal(hist.sum(axis=1), n):
        raise RuntimeError('Synthetic bag counts do not add up')
    return bag_features(hist), positives / n


def model_bank():
    return {
        'ridge': make_pipeline(StandardScaler(), Ridge(alpha=10)),
        'kernel_ridge': make_pipeline(StandardScaler(), KernelRidge(alpha=.15, kernel='rbf', gamma=.005)),
        'boosting': HistGradientBoostingRegressor(max_iter=100, max_leaf_nodes=7,
                                                  l2_regularization=1, early_stopping=False),
    }


def summarize_arms(key, truth, bank, sets, champion):
    """Same lots, same integer rule as the archived champion."""
    parts = []
    for sample, seeds in sets.items():
        for seed, lots, order in partitions(len(truth), 20, seeds):
            actual = aggregate(truth, lots, 20)
            sizes = np.bincount(lots, minlength=20)
            c = champion.loc[(sample, seed)]
            for (method, generator, synth_seed), p in bank.items():
                error = round_counts(aggregate(p, lots, 20), sizes) - actual
                ae = abs(error)
                mae, mae14 = ae.mean(), ae[order[:14]].mean()
                parts.append(dict(method=method, generator=generator, synth_seed=synth_seed,
                                  sample=sample, seed=seed, mae20=mae, mae14=mae14,
                                  d20_champ=mae-c.mae, d14_champ=mae14-c.mae14))
    paired = pd.DataFrame(parts)
    keys = ['sample', 'seed']
    for metric in ('mae20', 'mae14'):
        v7 = paired[paired.method.eq('v7_full')].set_index(keys)[metric]
        paired[f'd{metric[3:]}_v7'] = paired[metric] - v7.reindex(pd.MultiIndex.from_frame(paired[keys])).to_numpy()
    cols = ['mae20', 'mae14', 'd20_champ', 'd14_champ', 'd20_v7', 'd14_v7']
    return [key | r for r in paired.groupby(['method', 'generator', 'synth_seed', 'sample'],
                                             sort=False)[cols].mean().reset_index().to_dict('records')]


def screen_fold(tr, va, fields, fr, v7, caps, archive, historical, key, sets):
    before_fit()
    X = va.drop(columns=Y)
    baseline, q = infer(fit_models(tr, fields, v7), X, 'v7_full')
    anchor, quality = float(baseline.mean()), q['weight']
    if not np.isclose(anchor, historical.loc['v7', 'rate'], rtol=0, atol=1e-8):
        raise RuntimeError(f'V7 archive replay mismatch: {key}')
    label = tr[Y].to_numpy()
    month, source_months = pd.factorize(tr[DATE], sort=True)
    strata = month * 2 + label
    fit, keep = train_test_split(np.arange(len(tr)), train_size=.6, stratify=strata, random_state=fr['seed'])
    train, test = train_test_split(keep, test_size=.5, stratify=strata[keep], random_state=fr['seed'])
    before_fit()
    design = fit_design(tr.iloc[fit], fields, v7)
    a = np.column_stack(matrix(design, tr))
    before_fit()
    beta, offsets = fit_shared(a[fit], label[fit], month[fit], c=v7['C'])
    z = a @ beta
    cuts = np.quantile(z[fit], np.arange(1, SCORE_BINS) / SCORE_BINS)
    code = encode(tr, z, cuts)
    zz = np.column_stack(matrix(design, X)) @ beta
    target = bag_features(np.bincount(encode(X, zz, cuts), minlength=CELLS))
    train_pool = source_grid(code, month, label, train)
    test_pool = source_grid(code, month, label, test)
    checks = {g: simulate(test_pool, g, TEST_SEED, 512) for g in (*GENERATORS, 'score_tilt')}
    for i, m in enumerate(source_months):
        ix = test[month[test] == i]
        checks['real_source_' + m.strftime('%Y-%m')] = (
            bag_features(np.bincount(code[ix], minlength=CELLS)), np.array([label[ix].mean()]))
    bank = {('v7_full', 'control', -1): baseline}
    synth_rows, rates = [], []
    for generator in GENERATORS:
        for seed in SYNTH_SEEDS:
            bx, by = simulate(train_pool, generator, seed, N_BAGS)
            for name, model in model_bank().items():
                before_fit()
                model.fit(bx, by)
                item = dict(method=name, generator=generator, synth_seed=seed)
                raw = float(model.predict(target)[0])
                proposed = caps['weight'] * (raw - anchor)
                delta = quality * float(np.clip(proposed, -caps['cap'], caps['cap']))
                bank[name, generator, seed] = reconcile(baseline, anchor + delta, 1) if delta else baseline
                rates.append(key | item | dict(raw_rate=raw, anchor_rate=anchor, final_rate=anchor+delta,
                                               cap_bound=abs(proposed) >= caps['cap'], quality=quality))
                for scenario, (cx, cy) in checks.items():
                    error = model.predict(cx) - cy
                    synth_rows.append(key | item | dict(check=scenario, n=len(cy),
                                                        mae_pp=100*abs(error).mean(), bias_pp=100*error.mean()))
    # Target labels appear only after every candidate has been fitted and produced.
    truth = va[Y].to_numpy()
    truth_rate = float(truth.mean())
    if not np.isclose(truth_rate, historical.loc['v7', 'actual'], rtol=0, atol=1e-12):
        raise RuntimeError(f'Archive truth mismatch: {key}')
    rows = summarize_arms(key, truth, bank, sets, archive)
    v7_row = next(x for x in rows if x['method'] == 'v7_full' and x['sample'] == 'paired')
    if not np.isclose(v7_row['mae14'], historical.loc['v7', 'mae14'], rtol=0, atol=1e-12):
        raise RuntimeError(f'Archive lot replay mismatch: {key}')
    d = np.mean(expit(zz + np.median(offsets)))
    metadata = key | dict(n_target=len(va), n_scorer_fit=len(fit), n_bag_pool=len(train),
                          n_disjoint_source_test=len(test), source_months=[m.strftime('%Y-%m') for m in source_months],
                          v7_full_rate=anchor, bag_micro_mean_rate=float(d), truth_rate=truth_rate,
                          champion_rate=float(historical.loc['ebm_cap', 'rate']))
    for row in rates:
        row.update(truth_rate=truth_rate, raw_signed_pp=100*(row['raw_rate']-truth_rate),
                   applied_pp=100*(row['final_rate']-anchor))
    # Include the archived control itself as well as differences to it.
    for sample in sets:
        ss = archive.xs(sample)
        base = next(r for r in rows if r['method'] == 'v7_full' and r['sample'] == sample)
        rows.append(key | dict(method='ebm_cap_archive', generator='control', synth_seed=-1,
                               sample=sample, mae20=ss.mae.mean(), mae14=ss.mae14.mean(),
                               d20_champ=0., d14_champ=0., d20_v7=-base['d20_champ'], d14_v7=-base['d14_champ']))
    return rows, rates, synth_rows, metadata


def run(out):
    before_fit()
    fr, v7, caps, pr = [json.loads(f.read_text()) for f in CONFIGS]
    lots = dict(fold=fr['partition_seeds'], paired=list(range(pr['seed_start'], pr['seed_start']+pr['partitions'])))
    out.mkdir(parents=True, exist_ok=False)
    paths = [*CONFIGS, ARCHIVE, ATTACK, DATA/'entrenamiento.csv', DATA/'diccionario.xlsx', Path(__file__)]
    manifest = dict(hashes={f.as_posix(): sha(f) for f in paths}, train_stop=TRAIN_STOP.isoformat(),
                    threads=1, sklearn=sklearn.__version__, numpy=np.__version__, pandas=pd.__version__,
                    synth_seeds=SYNTH_SEEDS, synth_test_seed=TEST_SEED, train_bags=N_BAGS,
                    score_bins=SCORE_BINS, bag_sizes=BAG_SIZES, rate_bounds=RATE_BOUNDS, lots=lots,
                    cap=caps['cap'], weight=caps['weight'], started_lima=datetime.now(LIMA).isoformat())
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    archive = pd.read_csv(ARCHIVE).query("scenario == 'observed' and method == 'restos'")
    attack = pd.read_csv(ATTACK).query("scenario == 'observed' and method in ['ebm_cap', 'v7']")
    data, fields = load(DATA)
    if set(data[DATE].dt.strftime('%Y-%m')) != {'2025-05', '2025-06', '2025-07', '2025-08'}:
        raise RuntimeError('Worker A accepts only the four historical source/target months')
    folds = [(p, m, i, j) for p in ('rolling', 'embargo') for m, i, j in splits(data[DATE], p)]
    if len(folds) != len(FOLDS) or {(p, m) for p, m, _, _ in folds} != FOLDS:
        raise RuntimeError('Unexpected historical folds')
    metrics, rates, synth, meta = [], [], [], []
    for p, m, i, j in folds:
        start = perf_counter()
        key = dict(protocol=p, month=m)
        ref = archive[(archive.protocol == p) & (archive.month == m)].set_index(['sample', 'seed'], verify_integrity=True)
        if set(ref.index) != {(s, z) for s, seeds in lots.items() for z in seeds}:
            raise RuntimeError(f'Partition archive mismatch: {key}')
        historical = attack[(attack.protocol == p) & (attack.month == m)].set_index('method', verify_integrity=True)
        if not np.isclose(ref.xs('paired').mae14.mean(), historical.loc['ebm_cap', 'mae14'], rtol=0, atol=1e-12):
            raise RuntimeError(f'Champion archives disagree: {key}')
        a, b, c, d = screen_fold(data.loc[i], data.loc[j], fields, fr, v7, caps, ref, historical, key, lots)
        metrics.extend(a)
        rates.extend(b)
        synth.extend(c)
        meta.append(d | dict(seconds=perf_counter()-start))
        for name, rows in [('fold_metrics', metrics), ('rates', rates), ('synthetic_checks', synth), ('fold_sources', meta)]:
            pd.DataFrame(rows).to_csv(out/(name+'.csv'), index=False)
        print(p, m, f'{meta[-1]["seconds"]:.1f}s', flush=True)
    frame = pd.DataFrame(metrics).query("sample == 'paired'")
    groups = ['method', 'generator', 'synth_seed']
    blocks = []
    for name, frame_slice in [('rolling', frame.query("protocol == 'rolling'")),
                              ('embargo', frame.query("protocol == 'embargo'")),
                              ('normal', frame.query("protocol == 'rolling' and month != '2025-07'")),
                              ('july', frame.query("protocol == 'rolling' and month == '2025-07'"))]:
        cols = ['mae20', 'mae14', 'd20_champ', 'd14_champ', 'd20_v7', 'd14_v7']
        blocks.append(frame_slice.groupby(groups, sort=False)[cols].mean().reset_index().assign(block=name))
    pd.concat(blocks, ignore_index=True).to_csv(out/'summary.csv', index=False)
    by_seed = pd.DataFrame(rates).groupby(['protocol', 'month', 'method', 'generator'])
    by_seed.agg(raw_min=('raw_rate', 'min'), raw_max=('raw_rate', 'max'),
                applied_min_pp=('applied_pp', 'min'), applied_max_pp=('applied_pp', 'max'),
                capped_seeds=('cap_bound', 'sum')).reset_index().to_csv(out/'seed_stability.csv', index=False)
    manifest.update(completed_lima=datetime.now(LIMA).isoformat(), output_hashes={
        f.name: sha(f) for f in out.glob('*.csv')})
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=DEST)
    args = parser.parse_args()
    with threadpool_limits(limits=1):
        run(args.out)
