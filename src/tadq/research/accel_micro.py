"""Five-fold micro comparison, holding v7's macro projection and guard fixed."""
from time import perf_counter

import numpy as np
import pandas as pd
from joblib import parallel_config
from scipy.optimize import minimize
from scipy.special import expit, logit
from sklearn.linear_model import LogisticRegression

from tadq.data import CATS, DATE, Y, require
from tadq.evaluation import aggregate, metrics, partitions, reconcile
from tadq.models import fit_model, predict, prepare
from .regime import fit_shared, logits
from .v7 import controlled_rate, fit_design, matrix, quality, transport


BASE = {
    'v7_full': 'baseline', 'uniform': 'baseline', 'E01_ebm': 'ebm',
    'E03_elastic_net': 'elastic_net', 'E04_multitask': 'multitask',
    'catboost': 'control', 'lightgbm': 'control',
}
STACK = tuple(n for n in BASE if n != 'uniform')
META = {'stack_uniform': 'stack', 'E11_stack_oot': 'stack', 'E12_platt_oot': 'calibration'}


def fit_scores(train, target, fields, cfg, v7, frozen):
    """No target labels are accepted; every transformer is fitted on train."""
    from interpret.glassbox import ExplainableBoostingClassifier

    require(Y not in target, 'Target externo/interno debe llegar sin etiquetas')
    y = train[Y].to_numpy()
    groups, _ = pd.factorize(train[DATE], sort=True)
    seed, threads = frozen['seed'], cfg['threads']
    seconds, scores = {}, {}
    start = perf_counter()
    design = fit_design(train, fields, v7)
    a, b = (np.column_stack(matrix(design, frame)) for frame in (train, target))
    seconds['design'] = perf_counter() - start
    start = perf_counter()
    beta, alpha = fit_shared(a, y, groups, c=v7['C'])
    z = b @ beta
    scores['v7_full'] = z + np.median(alpha)
    historical = np.bincount(groups, weights=y) / np.bincount(groups)
    guard = quality(design, target, v7)['weight']
    rate = controlled_rate(historical, transport(z, alpha), guard, v7['composition_cap'], .12)
    scores['uniform'] = np.zeros(len(target))
    seconds['v7_full'] = perf_counter() - start

    start = perf_counter()
    ebm = ExplainableBoostingClassifier(**cfg['ebm'], random_state=seed, n_jobs=threads)
    with parallel_config(backend='threading'):
        ebm.fit(a, y)
    scores['E01_ebm'] = ebm.decision_function(b)
    seconds['E01_ebm'] = perf_counter() - start

    start = perf_counter()
    net = LogisticRegression(**cfg['elastic_net'], solver='saga', penalty='elasticnet', random_state=seed)
    net.fit(a, y)
    require(net.n_iter_.max() < net.max_iter, 'Elastic Net no convergió')
    scores['E03_elastic_net'] = net.decision_function(b)
    seconds['E03_elastic_net'] = perf_counter() - start

    start = perf_counter()
    # Shared slopes + shrunk task deviations. The future task has deviation zero;
    # no date/group indicator is passed to the predictor. One task cannot identify deviations.
    multitask_fallback = len(alpha) < 2
    if multitask_fallback:
        scores['E04_multitask'] = scores['v7_full'].copy()
    else:
        scale = np.sqrt(cfg['multitask_deviation_C'] / v7['C'])
        task_x = [a * (groups == j)[:, None] * scale for j in range(len(alpha))]
        beta_task, intercept = fit_shared(np.column_stack([a, *task_x]), y, groups, c=v7['C'])
        scores['E04_multitask'] = b @ beta_task[:a.shape[1]] + np.median(intercept)
    seconds['E04_multitask'] = perf_counter() - start

    for name in ('catboost', 'lightgbm'):
        start = perf_counter()
        model, vocab = fit_model(name, train[list(fields)], y, CATS, dict(frozen, threads=threads))
        if name == 'catboost':
            x = prepare(target[list(fields)], CATS, name)
            p = model.predict_proba(x, thread_count=threads)[:, 1]
        else:
            p = predict(model, vocab, name, target[list(fields)], CATS)
        scores[name] = logits(p)
        seconds[name] = perf_counter() - start
    return scores, rate, guard, multitask_fallback, seconds


def eligible_oot(outer_month, outer_train, protocol, known_months):
    """Audit all past candidates, including outer embargo and empty inner history."""
    months = sorted(set(pd.Period(m, 'M') for m in known_months))
    outer_month = pd.Period(outer_month, 'M')
    allowed = set(pd.Period(m, 'M') for m in outer_train)
    lag = int(protocol == 'embargo')
    require(protocol in ('rolling', 'embargo'), 'Protocolo OOT inesperado')
    require(allowed == {m for m in months if m < outer_month - lag}, 'Historia externa inesperada')
    rows = []
    for candidate in (m for m in months if m < outer_month):
        inner = sorted(m for m in allowed if m < candidate - lag)
        reason = ('outer_labels_unavailable' if candidate not in allowed else
                  'empty_inner_train' if not inner else 'eligible')
        rows.append(dict(oot_month=str(candidate), inner_train_months=[str(m) for m in inner],
                         eligible=reason == 'eligible', reason=reason))
    return rows


def stack_matrix(scores):
    z = np.column_stack([scores[m] for m in STACK])
    # Removing portfolio-level score intercepts leaves all reanchored predictions unchanged.
    return z - z.mean(axis=0)


def fit_meta(scores, oot, cfg):
    """Fit composition only: OOT actual prevalence is used solely inside the loss."""
    x = stack_matrix(scores)
    prior = np.full(x.shape[1], 1 / x.shape[1])
    stack_cfg, calib_cfg = cfg['stack'], cfg['calibration']
    weights, slope = prior.copy(), 1.0
    stack_ok = len(oot) >= stack_cfg['min_oot_months']
    calib_ok = len(oot) >= calib_cfg['min_oot_months']
    audit = {}
    months = [block['month'] for block in oot]
    for name, ok, arm, fallback in [
        ('E11_stack_oot', stack_ok, stack_cfg, 'stack_uniform'),
        ('E12_platt_oot', calib_ok, calib_cfg, 'v7_full'),
    ]:
        audit[name] = dict(eligible=ok, used_months=months if ok else [],
                           minimum_months=arm['min_oot_months'],
                           status='fitted' if ok else 'insufficient_oot_months',
                           fallback=None if ok else fallback)

    blocks = []
    if stack_ok or calib_ok:
        for o in oot:
            y, parts = o['y'], o['parts']
            k = o['lots']
            blocks.append((stack_matrix(o['scores']), float(y.mean()), o['guard'],
                           [(lots, aggregate(y, lots, k)) for _, lots, _ in parts], k))

    def loss(w=None, s=None):
        errors = []
        for z, r, guard, counts, k in blocks:
            raw = z @ w if w is not None else z[:, 0] * s  # first arm is v7
            p = reconcile(expit(raw), r, guard)
            errors.append(np.mean([np.abs(aggregate(p, lots, k) - real).mean() for lots, real in counts]))
        return float(np.mean(errors))

    if stack_ok:
        def objective(w):
            return loss(w=w) + stack_cfg['penalty'] * np.square(w - prior).sum()

        fit = minimize(objective, prior, method='SLSQP', bounds=[(0, 1)] * len(prior),
                       constraints=[{'type': 'eq', 'fun': lambda w: w.sum() - 1}],
                       options={'maxiter': 150, 'ftol': 1e-7})
        if (fit.success and np.isfinite(fit.x).all() and abs(fit.x.sum() - 1) < 1e-8
                and fit.fun <= objective(prior) + 1e-8):
            weights = fit.x
        else:
            audit['E11_stack_oot'].update(status='optimizer_fallback', fallback='stack_uniform')
    if calib_ok:
        slope = min(calib_cfg['slopes'], key=lambda s: (loss(s=s) + calib_cfg['penalty'] * (s-1)**2, abs(s-1)))

    audit['E11_stack_oot']['weights'] = dict(zip(STACK, map(float, weights)))
    audit['E12_platt_oot']['logit_slope'] = float(slope)
    return {'stack_uniform': x @ prior, 'E11_stack_oot': x @ weights,
            'E12_platt_oot': scores['v7_full'] * slope}, audit


def evaluate(scores, y, rate, guard, parts, k):
    rows = []
    for name, z in scores.items():
        p = reconcile(expit(z), rate, guard)
        require(abs(p.mean() - rate) < 1e-10, 'Macro v7 no conservada')
        oracle = reconcile(p, float(y.mean()), 1)
        m = metrics(y, p, parts, k, probability=False)
        rows.append(dict(method=name, family=(BASE | META)[name], mae=m['mae'],
                         rate=m['rate'], actual_rate=m['actual_rate'],
                         oracle_mae=metrics(y, oracle, parts, k, probability=False)['mae']))
    return rows


def make_block(month, scores, validation, guard, frozen):
    k = frozen['competition']['lots']
    return dict(month=month, scores=scores, y=validation[Y].to_numpy(), guard=guard,
                parts=list(partitions(len(validation), k, frozen['partition_seeds'])), lots=k)
