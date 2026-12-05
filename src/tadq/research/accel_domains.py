"""Soft financial experts and month-environment risk objectives.

Only covariates enter the predictors. Month indexes training risks (and the
existing v7 nuisance intercepts); no validation month is passed to a predictor.
"""
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, logsumexp


def solve(objective, start, cfg):
    fit = minimize(objective, start, jac=True, method='L-BFGS-B', options={
        'maxiter': cfg['max_iter'], 'ftol': 1e-13,
        'gtol': cfg['gradient_limit'] / 10,
    })
    loss, grad = objective(fit.x)
    error = float(np.linalg.norm(grad, ord=np.inf))
    if not np.isfinite(loss) or not np.isfinite(error) or error > cfg['gradient_limit']:
        raise RuntimeError(f'Optimización no convergió: {fit.message}; grad={error:g}')
    return fit.x, dict(iterations=int(fit.nit), grad_inf=error)


def environment_objective(x, y, groups, l2, method, strength):
    """Logistic group risks and their analytic gradient, with a shared bias.

    Group DRO uses an entropy-regularized worst-group risk (temperature
    `strength`); V-REx uses population risk variance. For IRMv1 the dummy
    multiplier scales the entire shared logit, including its bias.
    """
    n = np.bincount(groups)
    k = len(n)
    group_mean = lambda v: np.bincount(groups, weights=v, minlength=k) / n
    row_weight = 1 / (k * n[groups])

    def objective(theta):
        beta, bias = theta[:-1], theta[-1]
        z = x @ beta + bias
        p = expit(z)
        residual = p - y
        risks = group_mean(np.logaddexp(0, z) - y * z)
        value = risks.mean()
        dz = row_weight * residual
        if method == 'group_dro':
            scaled = risks / strength
            norm = logsumexp(scaled)
            value = strength * (norm - np.log(k))
            dz *= k * np.exp(scaled - norm)[groups]
        elif method == 'vrex':
            centered = risks - value
            value += strength * np.mean(centered**2)
            dz *= 1 + 2 * strength * centered[groups]
        elif method == 'irm':
            penalty_grad = group_mean(z * residual)
            value += strength * np.mean(penalty_grad**2)
            dz += (2 * strength * row_weight * penalty_grad[groups]
                   * (residual + z * p * (1 - p)))
        elif method != 'erm':
            raise ValueError(f'Objetivo no reconocido: {method}')
        return (float(value + l2 * np.dot(beta, beta) / 2),
                np.r_[x.T @ dz + l2 * beta, dz.sum()])

    return objective


def fit_environment(x, y, groups, c, method, schedule, start, cfg):
    theta, runs = start, []
    for strength in schedule:
        objective = environment_objective(x, y, groups, 1 / (len(y) * c), method, strength)
        theta, stats = solve(objective, theta, cfg)
        runs.append(dict(strength=strength, **stats))
    return theta, runs


def financial_gates(x, n_numeric, blocks, temperature, global_prior):
    """Fixed routing by activity relative to historical scale and block coverage."""
    if not 0 < global_prior < 1 or temperature <= 0:
        raise ValueError('Hiperparámetros de gating inválidos')
    logits = [np.full(len(x), np.log(global_prior))]
    log_prior = np.log((1 - global_prior) / len(blocks))
    for ids in blocks:
        observed = 1 - x[:, ids + n_numeric]
        coverage = observed.mean(axis=1)
        activity = (np.maximum(x[:, ids], 0) * observed).sum(axis=1)
        activity /= np.maximum(observed.sum(axis=1), 1)
        availability = np.full(len(x), -np.inf)
        np.log(coverage, out=availability, where=coverage > 0)
        logits.append(log_prior + availability + activity / temperature)
    z = np.column_stack(logits)
    return np.exp(z - logsumexp(z, axis=1, keepdims=True))


def fit_soft_experts(x, y, xv, z, zv, n_numeric, blocks, cfg):
    """Gate-weighted residual experts on v7, mixed on probability scale.

    Each expert learns a correction only on its block. If its block is fully
    missing, routing to it is zero; the global expert is always available.
    """
    gate = cfg['soft_gating']
    route = lambda a: financial_gates(a, n_numeric, blocks, gate['temperature'], gate['global_prior'])
    w, wv = route(x), route(xv)
    prediction = wv[:, 0] * expit(zv)
    diagnostics = []
    for j, ids in enumerate(blocks, 1):
        cols = np.r_[ids, ids + n_numeric]
        a = np.ascontiguousarray(x[:, cols])
        mass = w[:, j].sum()
        if mass <= 0:
            prediction += wv[:, j] * expit(zv)
            diagnostics.append(dict(status='unsupported'))
            continue
        row_weight = w[:, j] / mass
        l2 = 1 / (gate['expert_c'] * mass)

        def objective(theta):
            score = z + a @ theta[:-1] + theta[-1]
            d = row_weight * (expit(score) - y)
            loss = row_weight @ (np.logaddexp(0, score) - y * score)
            return (float(loss + l2 * np.dot(theta, theta) / 2),
                    np.r_[a.T @ d, d.sum()] + l2 * theta)

        theta, info = solve(objective, np.zeros(a.shape[1] + 1), cfg)
        prediction += wv[:, j] * expit(zv + xv[:, cols] @ theta[:-1] + theta[-1])
        diagnostics.append(dict(status='ok', **info))
    return prediction, dict(train_gate=w.mean(axis=0).tolist(), target_gate=wv.mean(axis=0).tolist(),
                            experts=diagnostics)
