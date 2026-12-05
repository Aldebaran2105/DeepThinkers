"""Cross-fitted transport of a binary mean under covariate shift.

Identification requires overlap and an invariant E[Y|X]. Neither DR nor
balance protects against a change in that conditional mean.
"""
from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from scipy.special import logsumexp
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import KFold, StratifiedKFold

from tadq.data import DATE, Y
from .v7 import fit_design, matrix


@dataclass(frozen=True)
class Settings:
    inner_folds: int = 5
    outcome_c: float = 0.02
    domain_c: float = 0.02
    ratio_cap: float = 10.0
    balance_ridge: float = 0.05


def transport_rates(y, source_pred, target_pred, weights):
    """PCC, Hájek weighted rate, and PCC + Hájek weighted OOF residual."""
    pcc = float(np.mean(target_pred))
    rates = {'pcc': pcc}
    for name, w in weights.items():
        rates[name] = float(np.average(y, weights=w))
        rates['dr_' + name] = pcc + float(np.average(y - source_pred, weights=w))
    # Keep these raw for diagnostics; constrain only the operational forecast.
    return rates


def entropy_tilt(source, target, ridge):
    """Regularized exponential tilt; fit only on the two training blocks."""
    moments = target.mean(axis=0)

    def objective(beta):
        z = source @ beta
        normalizer = logsumexp(z)
        w = np.exp(z - normalizer)
        loss = normalizer - np.log(len(source)) - moments @ beta + ridge / 2 * (beta @ beta)
        grad = source.T @ w - moments + ridge * beta
        return loss, grad

    fit = minimize(objective, np.zeros(source.shape[1]), jac=True, method='L-BFGS-B',
                   options={'gtol': 1e-7, 'ftol': 1e-13, 'maxiter': 300})
    if not fit.success or np.max(np.abs(fit.jac)) > 1e-5:
        raise RuntimeError(f'El balance entrópico no convergió: {fit.message}')
    return fit.x, logsumexp(source @ fit.x) - np.log(len(source))


def balance_stats(source, target, w):
    """Held-out feature gaps in units of the unweighted pooled SD."""
    scale = np.sqrt((source.var(axis=0) + target.var(axis=0)) / 2)
    keep = scale > 1e-8
    gap = np.abs(np.average(source, weights=w, axis=0) - target.mean(axis=0))
    smd = gap[keep] / scale[keep]
    # Constant features can still show complete separation across domains.
    return dict(mean_abs_smd=float(smd.mean()) if len(smd) else 0.,
                max_abs_smd=float(smd.max()) if len(smd) else 0.,
                disjoint_constant_features=int((~keep & (gap > 1e-8)).sum()),
                ess=float(w.sum() ** 2 / np.dot(w, w)),
                max_weight=float(w.max()), mean_weight=float(w.mean()))


def crossfit(source, target, fields, design_cfg, seed, settings=Settings()):
    """No target labels accepted; each row is evaluated out of both nuisance fits."""
    if Y in target:
        raise ValueError('El cross-fitting solo acepta covariables del destino')
    y = source[Y].to_numpy()
    ps, pt = np.full(len(source), np.nan), np.full(len(target), np.nan)
    weights = {key: np.full(len(source), np.nan)
               for key in ('density_ratio', 'density_ratio_cap10', 'entropy_balance')}
    diagnostics = []
    source_splits = StratifiedKFold(settings.inner_folds, shuffle=True, random_state=seed)
    target_splits = KFold(settings.inner_folds, shuffle=True, random_state=seed + 1)
    for fold, ((it, iv), (jt, jv)) in enumerate(zip(
        source_splits.split(source, source[DATE]), target_splits.split(target)
    ), start=1):
        design = fit_design(source.iloc[it], fields, design_cfg)
        xs, xt, vs, vt = [np.column_stack(matrix(design, frame.iloc[idx]))
                          for frame, idx in ((source, it), (target, jt),
                                             (source, iv), (target, jv))]
        outcome = LogisticRegression(C=settings.outcome_c, max_iter=500).fit(xs, y[it])
        ps[iv], pt[jv] = outcome.predict_proba(vs)[:, 1], outcome.predict_proba(vt)[:, 1]
        domain = LogisticRegression(C=settings.domain_c, max_iter=500)
        domain.fit(np.vstack((xs, xt)), np.repeat([0, 1], [len(xs), len(xt)]))
        log_odds_s = domain.decision_function(vs)
        log_odds_t = domain.decision_function(vt)
        # Convert sample domain odds to the population density ratio p_t / p_s.
        ratio = np.exp(log_odds_s + np.log(len(xs) / len(xt)))
        tilt, normalizer = entropy_tilt(xs, xt, settings.balance_ridge)
        weights['density_ratio'][iv] = ratio
        weights['density_ratio_cap10'][iv] = np.minimum(ratio, settings.ratio_cap)
        weights['entropy_balance'][iv] = np.exp(vs @ tilt - normalizer)
        auc = roc_auc_score(np.repeat([0, 1], [len(vs), len(vt)]), np.r_[log_odds_s, log_odds_t])
        for method, w in [('unweighted', np.ones(len(iv)))] + [(k, v[iv]) for k, v in weights.items()]:
            diagnostics.append(dict(inner_fold=fold, method=method, source_n=len(iv), target_n=len(jv),
                                    domain_auc=float(auc), ratio_cap_share=float((ratio > settings.ratio_cap).mean()),
                                    **balance_stats(vs, vt, w)))
    if not all(np.isfinite(v).all() for v in (ps, pt, *weights.values())):
        raise RuntimeError('El cross-fitting generó predicciones o pesos no finitos')
    return pt, transport_rates(y, ps, pt, weights), diagnostics


def synthetic_controls():
    """Exact two-cell expectations, independent of training files and sampling noise."""
    xs = np.repeat([0, 1], [80, 20])
    xt = np.repeat([0, 1], [25, 75])
    outcome = np.array([.10, .50])
    ratio = np.array([.25 / .80, .75 / .20])
    wrong_m = np.array([.15, .15])
    wrong_w = np.ones(2)
    cases = {
        'no_shift': (xs, outcome, wrong_m, wrong_w, True),
        'both_correct': (xt, outcome, outcome, ratio, True),
        'outcome_only_correct': (xt, outcome, outcome, wrong_w, True),
        'ratio_only_correct': (xt, outcome, wrong_m, ratio, True),
        'both_wrong': (xt, outcome, wrong_m, wrong_w, False),
        'concept_shift': (xt, outcome + .08, outcome, ratio, False),
    }
    for name, (target, target_mean, m, w, should_recover) in cases.items():
        rates = transport_rates(outcome[xs], m[xs], m[target], {'density_ratio': w[xs]})
        truth = float(target_mean[target].mean())
        error = float(rates['dr_density_ratio'] - truth)
        yield dict(scenario=name, actual_rate=truth, **rates, dr_error=error,
                   pass_control=bool(np.isclose(error, 0, atol=1e-12) == should_recover))
