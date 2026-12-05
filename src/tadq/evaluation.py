import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.special import expit, logit
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score


def splits(dates, protocol):
    dates = pd.Series(dates)
    months = sorted(dates.dt.to_period('M').unique())
    for month in months:
        periods = dates.dt.to_period('M')
        if protocol == 'lomo':
            fit = periods != month
        elif protocol in {'rolling', 'embargo'}:
            fit = periods < month - int(protocol == 'embargo')
        else:
            raise ValueError('Protocolo no reconocido')
        if fit.any():
            yield str(month), fit, periods == month


def partitions(n, k, seeds):
    if not 1 <= k <= n:
        raise ValueError('Número de lotes incompatible')
    for seed in seeds:
        rng = np.random.default_rng(seed)
        assignment = rng.permutation(np.arange(n) % k)
        yield seed, assignment, rng.permutation(k)


def historical(fit, decay):
    if not 0 < decay <= 1:
        raise ValueError('Recency decay inválido')
    monthly = fit.groupby('FECHA').TARGET.mean().sort_index()
    periods = monthly.index.to_period('M').asi8
    return dict(last=monthly.iloc[-1], mean=monthly.mean(), pooled=fit.TARGET.mean(),
                median=monthly.median(), recency=np.average(monthly, weights=decay ** (periods[-1] - periods)))


def reconcile(p, rate, weight):
    p = np.asarray(p, dtype=float)
    if (p.ndim != 1 or not len(p) or not np.isfinite(p).all() or
            ((p < 0) | (p > 1)).any() or not 0 <= rate <= 1 or not 0 <= weight <= 1):
        raise ValueError('Probabilidad, tasa o lambda inválida')
    if weight == 0 or rate in (0, 1):
        return np.full(len(p), rate, dtype=float)
    scores = logit(np.clip(p, 1e-12, 1 - 1e-12))
    center = logit(rate)
    b = brentq(lambda d: expit(scores + d).mean() - rate,
               center - scores.max() - 1, center - scores.min() + 1)
    return (1 - weight) * rate + weight * expit(scores + b)


def aggregate(values, lots, k):
    return np.bincount(lots, weights=values, minlength=k)


def round_counts(counts, sizes):
    if not np.isfinite(counts).all() or ((counts < 0) | (counts > sizes + 1e-8)).any():
        raise ValueError('Conteos fuera de rango')
    counts = np.minimum(counts, sizes)
    out = np.floor(counts).astype(int)
    n = int(np.rint(counts.sum())) - out.sum()
    order = np.argsort(-(counts - out), kind='stable')
    out[order[:n]] += 1
    return out


def metrics(y, p, folds, k, probability=True):
    diff = float(p.sum() - y.sum())
    info = dict(rate=float(p.mean()), actual_rate=float(y.mean()), abs_rate_error=abs(diff) / len(y),
                bias_count=diff, abs_count_error=abs(diff), mae_lower_bound=abs(diff) / k)
    rows = []
    for seed, lots, order in folds:
        sizes = np.bincount(lots, minlength=k)
        real, estimate = (aggregate(v, lots, k) for v in (y, p))
        err = abs(estimate - real)
        rows.append(dict(seed=seed, mae=float(err.mean()), normalized_mae=float((err / sizes).mean()),
                         mae6=float(err[order[:6]].mean()) if k >= 20 else None,
                         mae14=float(err[order[6:20]].mean()) if k >= 20 else None,
                         rounded_mae=float(abs(round_counts(estimate, sizes) - real).mean()),
                         lot_absolute_errors=err.tolist()))
    info.update(mae=float(np.mean([r['mae'] for r in rows])),
                seed_sd=float(np.std([r['mae'] for r in rows])),
                normalized_mae=float(np.mean([r['normalized_mae'] for r in rows])), partitions=rows)
    if probability:
        info.update(brier=brier_score_loss(y, p), log_loss=log_loss(y, p, labels=[0, 1]),
                    auc=roc_auc_score(y, p) if np.unique(y).size == 2 else None)
    return info
