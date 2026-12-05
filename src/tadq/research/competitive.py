import numpy as np
from scipy.optimize import brentq, minimize
from scipy.special import expit
from scipy.stats import norm, hypergeom

from tadq.evaluation import aggregate, reconcile
from .regime import logits


def robust_location(a, radius):
    a = np.asarray(a)
    return brentq(lambda x: np.clip(x-a,-radius,radius).sum(), a.min(), a.max())


def macro_rates(p, z, offsets, rates, recency, cfg):
    med = np.median(offsets)
    center = robust_location(offsets, cfg['huber_radius_logit'])
    # Location shrinkage; not a fitted model of the time dynamics.
    n = len(offsets)
    pooled = (n*np.mean(offsets) + cfg['partial_pool_months']*med)/(n+cfg['partial_pool_months'])
    trimmed = np.sort(rates)[1:-1] if n >= 4 else rates
    return {'v6':p.mean(), 'median':np.median(rates), 'mean':np.mean(rates), 'last':rates[-1],
            'recency':recency, 'blend':.5*(p.mean()+np.median(rates)),
            'huber':expit(z+center).mean(), 'partial_pool':expit(z+pooled).mean(),
            'trimmed_or_mean':np.mean(trimmed)}


def train_aggregate(x, y, groups, beta, offsets, cfg, seed):
    """Fixed training-only pseudo-lots; Huber on residual sum / sqrt(size)."""
    rng = np.random.default_rng(seed)
    selections = []
    for _ in range(cfg['aggregate_draws']):
        for g in np.unique(groups):
            ix = rng.permutation(np.flatnonzero(groups == g))
            k = max(1, len(ix)//cfg['aggregate_batch'])
            lots = np.arange(len(ix)) % k
            selections.append((ix, lots, k, np.sqrt(np.bincount(lots))))
    total = sum(k for _,_,k,_ in selections)
    k = len(offsets)
    gamma = cfg['aggregate_gamma']

    def objective(t):
        b, a = t[:-k], t[-k:]
        z = x@b+a[groups]
        p = expit(z)
        r = p-y
        loss = (np.logaddexp(0,z)-y*z).mean()+np.dot(b,b)/(2*len(y))
        g = r/len(y)
        for ix, lots, m, size in selections:
            e = aggregate(r[ix], lots, m)/size
            ae = np.abs(e)
            loss += gamma*np.where(ae<=1, .5*e**2, ae-.5).sum()/total
            g[ix] += gamma/total * (np.clip(e,-1,1)/size)[lots]*p[ix]*(1-p[ix])
        return loss, np.r_[x.T@g+b/len(y), np.bincount(groups,weights=g,minlength=k)]

    def hessp(t, direction):
        p = expit(x@t[:-k]+t[-k:][groups])
        u = x@direction[:-k]+direction[-k:][groups]
        w = p*(1-p)
        v = w*u
        h = v/len(y)
        for ix, lots, m, size in selections:
            e = aggregate((p-y)[ix], lots, m)/size
            de = aggregate(v[ix], lots, m)/size
            h[ix] += gamma/total * (
                (de*(abs(e)<1)/size)[lots]*w[ix] +
                (np.clip(e,-1,1)/size)[lots]*v[ix]*(1-2*p[ix]))
        return np.r_[x.T@h+direction[:-k]/len(y), np.bincount(groups,weights=h,minlength=k)]

    fit = minimize(objective, np.r_[beta,offsets], jac=True, hessp=hessp, method='trust-ncg',
                   options={'maxiter':150,'gtol':1e-6})
    if not fit.success and np.max(np.abs(fit.jac)) > 1e-5:
        raise RuntimeError(f'Objetivo agregado: {fit.message}; gradiente {np.max(abs(fit.jac))}')
    return fit.x[:-k], fit.x[-k:]


def mixture_median(p, lots, k, rates, weights):
    probs = [reconcile(p, rate, 1) for rate in rates]
    means = np.array([aggregate(q,lots,k) for q in probs])
    sds = np.sqrt(np.array([aggregate(q*(1-q),lots,k) for q in probs])).clip(.01)
    weights = np.asarray(weights)/sum(weights)
    # Normal approximation to the mixture of conditionally independent counts.
    med = [brentq(lambda v: weights @ norm.cdf((v-m)/s)-.5,
                  min(m-10*s), max(m+10*s)) for m,s in zip(means.T,sds.T)]
    return np.clip(np.rint(med),0,np.bincount(lots,minlength=k))


def uncertainty(p, lots, k, draws, seed):
    rng = np.random.default_rng(seed)
    ix = [np.flatnonzero(lots == j) for j in range(k)]
    q = p.mean()
    size = np.array([len(v) for v in ix])
    mu = aggregate(p,lots,k)
    v = aggregate(p*(1-p),lots,k)
    hetero = np.column_stack([(rng.random((draws,len(j))) < p[j]).sum(axis=1) for j in ix])
    uniform = rng.binomial(size,q,size=(draws,k))
    npos = round(p.sum())
    # Exact fixed-total simulation only in the exchangeable uniform case.
    fixed = rng.multivariate_hypergeometric(size,npos,size=draws)
    result = {'normal_bernoulli_mae':float(np.sqrt(2/np.pi)*np.sqrt(v).mean()),
              'fixed_total_uniform_exact_marginal_mae':float(np.mean([
                  np.dot(abs(np.arange(s+1)-s*npos/len(p)),hypergeom.pmf(np.arange(s+1),len(p),npos,s))
                  for s in size]))}
    for name, a, b in [('heterogeneous_bernoulli',hetero,mu),('uniform_bernoulli',uniform,size*q),
                       ('uniform_fixed_total',fixed,size*npos/len(p)),('uniform_on_heterogeneous_world',hetero,size*q)]:
        e = abs(a-b).mean(axis=1)
        result[name] = float(e.mean())
        result[name+'_mc_se'] = float(e.std(ddof=1)/np.sqrt(draws))
    return result
