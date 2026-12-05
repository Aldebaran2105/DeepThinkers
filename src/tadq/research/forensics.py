import numpy as np
from scipy.optimize import minimize
from scipy.spatial.distance import cdist, jensenshannon
from scipy.special import expit
from scipy.stats import norm

from .regime import logits


def histogram_distances(a, b):
    a = (np.asarray(a) + .5) / (np.sum(a) + .5 * len(a))
    b = (np.asarray(b) + .5) / (np.sum(b) + .5 * len(b))
    return float(np.dot(b-a, np.log(b/a))), float(jensenshannon(a, b))


def eps(a):
    return np.clip(a, 1e-7, 1-1e-7)


def mmd(a, b):
    d = cdist(np.vstack([a, b]), np.vstack([a, b]), 'sqeuclidean')
    bandwidth = max(float(np.median(d)), 1e-12)
    k = np.exp(-d / (2*bandwidth))
    n, m = len(a), len(b)
    aa, bb = k[:n,:n], k[n:,n:]
    return (aa.sum()-n)/(n*(n-1))+(bb.sum()-m)/(m*(m-1))-2*k[:n,n:].mean()


def components(mu00, mu01, mu10, mu11, observed):
    """First index = behavior, second = population, 0 June, 1 July."""
    comp, behavior = mu01-mu00, mu10-mu00
    interaction = mu11-mu00-comp-behavior
    return dict(composition=comp, conditional=behavior, interaction=interaction,
                residual=observed-(mu11-mu00), composition_july=mu11-mu10,
                conditional_july=mu11-mu01, composition_symmetric=comp+interaction/2,
                conditional_symmetric=behavior+interaction/2)


def wilson(y, n):
    p, z = y/n, 1.95996398454
    denom = 1+z*z/n
    mid = (p+z*z/(2*n))/denom
    half = z*np.sqrt(p*(1-p)/n+z*z/(4*n*n))/denom
    return mid-half, mid+half


def bh(p):
    p = np.asarray(p)
    ranks = np.argsort(p)
    v = np.minimum.accumulate((p[ranks]*len(p)/np.arange(1,len(p)+1))[::-1])[::-1]
    result = np.empty_like(v)
    result[ranks] = np.clip(v,0,1)
    return result


def fit_link(p, y, form):
    l = logits(p)
    if form == 'additive':
        f, x, bounds = lambda s,t: eps(s+t[0]), [0.], [(-.95,.95)]
    elif form == 'multiplicative':
        f, x, bounds = lambda s,t: eps(s*np.exp(t[0])), [0.], [(-4,4)]
    elif form == 'logistic':
        f, x, bounds = lambda s,t: expit(logits(s)+t[0]), [0.], [(-8,8)]
    elif form == 'logistic_slope':
        f, x, bounds = lambda s,t: expit(logits(s)*t[1]+t[0]), [0.,1.], [(-8,8),(.05,4)]
    elif form == 'cloglog':
        f, x, bounds = lambda s,t: -np.expm1(np.exp(t[0])*np.log1p(-eps(s))), [0.], [(-8,8)]
    else:
        raise ValueError(form)

    def loss(t):
        q = eps(f(p,t))
        return -np.mean(y*np.log(q)+(1-y)*np.log1p(-q))

    if form in {'logistic', 'logistic_slope'}:
        design = np.column_stack([np.ones(len(l)),l]) if form=='logistic_slope' else np.ones((len(l),1))
        offset = 0 if form=='logistic_slope' else l
        def objective(t):
            z=design@t+offset
            return np.mean(np.logaddexp(0,z)-y*z), design.T@(expit(z)-y)/len(y)
        fit=minimize(objective,x,bounds=bounds,jac=True,method='L-BFGS-B')
    else:
        fit = minimize(loss,x,bounds=bounds,method='Powell',options={'xtol':1e-6,'ftol':1e-9})
    if not fit.success:
        raise RuntimeError(f'Link {form}: {fit.message}')
    return lambda s: eps(f(s,fit.x)), fit.x.tolist()
