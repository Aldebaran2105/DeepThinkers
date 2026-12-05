"""Worker C: broad local EBM residual correction from historical OOT folds only."""
import argparse
from datetime import datetime, timedelta, timezone
from importlib.metadata import version
from itertools import product
import json
import os
from pathlib import Path
import sys
from time import perf_counter

for name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[name] = '1'
sys.path.insert(0, str(Path('src').resolve()))
sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))

import numpy as np
import pandas as pd
from scipy.special import expit
from threadpoolctl import threadpool_limits

from competitive import load
from final_portfolio import CONFIGS, DATA
from run_v8 import evaluate
from tadq.data import DATE, Y, require, sha
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits
from tadq.research.accel_micro import eligible_oot
from tadq.research.final_portfolio import fit, infer
from tadq.research.v7 import matrix

OUT = Path('experiments/ultimate_final/c')
REF = Path('experiments/final_competitive_research/portfolio/fold_metrics.csv')
PRIVATE_CONFIG = Path('configs/final_predictive_attack/research.json')
HISTORY = ('2025-05', '2025-06', '2025-07', '2025-08')
CARD = 'MTOUSO_TARJETA_RCC'
AXES = ('MESES_PENDIENTES_MAX', 'NRO_MESES_ACTIVO_ENT_ULT60M')
LOCAL = dict(method='ebm_oot_prototype', prior_information=100., gain=.5, max_logit_offset=.25)
LIMA = timezone(timedelta(hours=-5))
STOP = datetime(2026, 12, 4, 17, tzinfo=LIMA)


def before_fit():
    require(datetime.now(LIMA) < STOP, 'No new training after 17:00 Lima')


def prototypes(frame, edges):
    """27 broad, overlapping cells; non-finite axes have their own states."""
    card = frame[CARD].to_numpy(float)
    states = [np.column_stack((card <= 0, card > 0, ~np.isfinite(card)))]
    for name, (lo, hi) in zip(AXES, edges):
        x = frame[name].to_numpy(float)
        valid = np.isfinite(x)
        h = np.where(valid, np.clip((x-lo)/(hi-lo), 0, 1), 0) if hi > lo else (x > lo).astype(float)
        states.append(np.column_stack((np.where(valid, 1-h, 0), np.where(valid, h, 0), ~valid)))
    return np.column_stack([states[0][:, i] * states[1][:, j] * states[2][:, k]
                            for i, j, k in product(range(3), repeat=3)])


def fit_residual(features, y, prediction):
    """Estimate local logit residuals from a genuinely OOT, macro-neutral EBM."""
    edges = np.nanquantile(features[list(AXES)].to_numpy(float), [.25, .75], axis=0).T
    require(np.isfinite(edges).all(), 'OOT prototype features lack support')
    membership = prototypes(features, edges)
    p = reconcile(prediction, float(y.mean()), 1)
    # Logistic score divided by local Fisher information plus a fixed shrinkage prior.
    info = membership.T @ (p * (1-p))
    local = (membership.T @ (y-p)) / (info + LOCAL['prior_information'])
    return edges, local


def paired_scores(y, bank, frozen, private):
    k = frozen['competition']['lots']
    methods = tuple(bank)
    rows = []
    oracle = {name: reconcile(p, float(y.mean()), 1) for name, p in bank.items()}
    for panel, seeds in [('frozen', frozen['partition_seeds']),
                         ('historical14', range(private['seed_start'], private['seed_start'] + private['partitions']))]:
        for seed, lots, order in partitions(len(y), k, seeds):
            truth = aggregate(y, lots, k)
            sizes = np.bincount(lots, minlength=k)
            for mode, predictions in [('operational', bank), ('oracle_macro', oracle)]:
                for name in methods:
                    guess = round_counts(aggregate(predictions[name], lots, k), sizes)
                    err = abs(guess-truth)
                    rows.append(dict(panel=panel, mode=mode, seed=seed, method=name,
                                     mae20=err.mean(), mae14=err[order[:14]].mean(),
                                     mae6=err[order[14:]].mean(), predicted_total=int(guess.sum()),
                                     actual_total=int(truth.sum())))
    return rows


def run(out):
    out.mkdir(parents=True, exist_ok=False)
    screen, v7, frozen, views, ebm = [json.loads(p.read_text()) for p in CONFIGS]
    private = json.loads(PRIVATE_CONFIG.read_text())
    packages = {p: version(p) for p in ('interpret-core', 'numpy', 'pandas', 'scipy', 'scikit-learn')}
    require(packages['interpret-core'] == ebm['ebm_version'], 'Unexpected EBM version')
    ebm['threads'] = 1
    paths = [Path(__file__), *CONFIGS, REF, PRIVATE_CONFIG, DATA/'entrenamiento.csv', DATA/'diccionario.xlsx',
             Path('src/tadq/research/final_portfolio.py'), Path('src/tadq/research/accel_micro.py'),
             Path('src/tadq/research/v7.py'), Path('src/tadq/evaluation.py')]
    manifest = dict(threads=1, packages=packages, local=LOCAL, features=[CARD, *AXES],
                    oot_policy='Same-protocol nested OOT only; the outer embargo applies to both fits.',
                    reference_reuse='Archived metrics verify champion replay; no archived OOT rows found. '
                                    'Fit once per unique source window, reuse sequential OOT corrections.',
                    inference_data='historical only', training_cutoff=STOP.isoformat(),
                    sha256={p.as_posix(): sha(p) for p in paths})
    (out/'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    ref = pd.read_csv(REF).query("method == 'ebm_cap'").set_index(['protocol', 'month'])
    frame, fields = load(DATA)
    period = frame[DATE].dt.strftime('%Y-%m')
    require(tuple(sorted(period.unique())) == HISTORY, 'Unexpected historical months')
    plan = {(protocol, month): (tr, te) for protocol in ('rolling', 'embargo')
            for month, tr, te in splits(frame[DATE], protocol)}
    expected = {(protocol, month) for protocol, months in ebm['folds'].items() for month in months}
    require(len(plan) == 5 and set(plan) == expected == set(ref.index), 'Frozen fold grid changed')

    metrics, pairs, provenance = [], [], []
    fitted, corrections = {}, {}
    for (protocol, month), (tr, te) in plan.items():
        started = perf_counter()
        key = dict(protocol=protocol, month=month)
        hist = tuple(sorted(period[tr].unique()))
        reused = hist in fitted
        if not reused:
            before_fit()
            fitted[hist] = fit(frame.loc[tr, [DATE, Y, *fields]], fields, v7, views['views'], ebm, frozen['seed'])
        b = fitted[hist]
        target = frame.loc[te, list(fields)]
        p, diag = infer(b, target, screen)
        champ = p['ebm_cap']
        w = diag['quality']
        rate = float(champ.mean())
        candidates = eligible_oot(month, hist, protocol, HISTORY)
        used = []
        offsets = []
        if len(hist) > 1 and w > 0:
            for source in candidates:
                if not source['eligible']:
                    continue
                inner_key = protocol, source['oot_month']
                itr, ite = plan[inner_key]
                require(not ((itr | ite) & ~tr).any() and not (itr & ite).any(), 'OOT isolation failed')
                require(list(sorted(period[itr].unique())) == source['inner_train_months'], 'Inner fit mismatch')
                if inner_key in corrections:
                    edges, local = corrections[inner_key]
                    offsets.append(prototypes(target, edges) @ local)
                    used.append(source['oot_month'])

        raw = b['ebm'].decision_function(np.column_stack(matrix(b['d'], target))) if w > 0 else None
        if raw is not None:
            np.testing.assert_allclose(reconcile(expit(raw), rate, w), champ, atol=1e-12, rtol=0)
        delta = np.zeros(len(target))
        if used:
            delta = LOCAL['gain'] * np.clip(np.mean(offsets, axis=0), -LOCAL['max_logit_offset'], LOCAL['max_logit_offset'])
            challenger = reconcile(expit(raw + delta), rate, w)
            status = 'oot_residual'
        else:
            challenger = champ.copy()
            status = 'single_source' if len(hist) == 1 else 'quality_guard' if not w else 'no_eligible_oot'
        require(abs(challenger.mean()-rate) < 1e-12 and (used or np.array_equal(challenger, champ)), 'Macro or fallback changed')

        # Outer labels enter only after both operational predictions are fixed. A correction
        # saved below can only be consumed later, if the whole fold is in that outer history.
        y = frame.loc[te, Y].to_numpy()
        bank = {'ebm_cap': champ, LOCAL['method']: challenger}
        lot_sets = list(partitions(len(y), frozen['competition']['lots'], frozen['partition_seeds']))
        results = {n: evaluate(y, v, lot_sets) for n, v in bank.items()}
        for metric in ('mae', 'oracle_mae', 'rate'):
            require(abs(results['ebm_cap'][metric]-ref.loc[(protocol, month), metric]) < 1e-7,
                    f'Champion mismatch: {protocol}/{month}/{metric}')
        metrics.extend(key | dict(method=n, status=status, **r) for n, r in results.items())
        pairs.extend(key | r for r in paired_scores(y, bank, frozen, private))
        if w > 0 and any(any(c['eligible'] and c['oot_month'] == month for c in eligible_oot(
                future, tuple(sorted(period[ftr].unique())), protocol, HISTORY))
                for (future_protocol, future), (ftr, _) in plan.items() if future_protocol == protocol and future > month):
            before_fit()
            corrections[protocol, month] = fit_residual(target, y, champ)
        provenance.append(key | dict(outer_train_months=hist, candidates=candidates, used_oot_months=used,
                                      status=status, quality=w, max_abs_logit_offset=float(abs(delta).max()),
                                      reused_champion_fit=reused, seconds=perf_counter()-started))
        print(protocol, month, status, round(provenance[-1]['seconds'], 2), flush=True)

    fold = pd.DataFrame(metrics)
    paired = pd.DataFrame(pairs)
    keys = ['protocol', 'month', 'panel', 'mode', 'seed']
    mae_cols = ['mae20', 'mae14', 'mae6']
    left = paired.query("method == 'ebm_cap'").set_index(keys)[mae_cols]
    right = paired[paired.method.eq(LOCAL['method'])].set_index(keys)[mae_cols]
    require(left.index.equals(right.index) and left.index.is_unique, 'Mismatched paired seeds')
    delta = (right-left).add_prefix('delta_').reset_index()
    summary = (delta.groupby(keys[:-1], sort=False)[['delta_'+name for name in mae_cols]].mean().reset_index())
    fl = fold[fold.method.eq('ebm_cap')].set_index(['protocol', 'month'])[['mae', 'oracle_mae', 'rate']]
    fr = fold[fold.method.eq(LOCAL['method'])].set_index(['protocol', 'month'])[['mae', 'oracle_mae', 'rate']]
    for name, table in [('fold_metrics', fold), ('lot_scores', paired), ('paired_deltas', delta),
                        ('paired_summary', summary), ('fold_deltas', (fr-fl).add_prefix('delta_').reset_index())]:
        table.to_csv(out/f'{name}.csv', index=False)
    (out/'oot_provenance.json').write_text(json.dumps(provenance, indent=2), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    with threadpool_limits(limits=1):
        run(parser.parse_args().out)
