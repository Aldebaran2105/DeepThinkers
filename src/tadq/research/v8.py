"""Small conditional-mixture and monthly event-intensity screens."""
import numpy as np
from scipy.optimize import brentq, minimize, minimize_scalar
from scipy.special import expit, logit


def mix(f0, f1, counts, tolerances, source_rate):
    """Saturated binary conditional logistic: one logit per stratum.

    The E-step uses Bayes' density ratio (equivalent to posterior odds
    divided by source prior odds), M-step uses the weighted group mean.
    """
    f0,f1,counts=map(lambda a:np.asarray(a,float),(f0,f1,counts))
    h=counts/counts.sum(); d=f1-f0
    def nll(p): return -np.dot(h,np.log(f0+p*d))
    def tv(p): return abs(h-(f0+p*d)).sum()/2
    fit=minimize_scalar(nll,bounds=(1e-7,1-1e-7),method='bounded',options={'xatol':1e-12})
    em=[]
    for ini in (.1,.5,.9):
        p=ini
        for it in range(500):
            nxt=np.dot(h,p*f1/(f0+p*d))
            if abs(p-nxt)<1e-8: break
            p=nxt
        em.append(float(nxt))
    best=minimize_scalar(tv,bounds=(0,1),method='bounded',options={'xatol':1e-12})
    bounds=[]
    for tol in tolerances:
        if best.fun>tol+1e-10:
            bounds.append(None);continue
        lo=0. if tv(0)<=tol else brentq(lambda p:tv(p)-tol,0,best.x)
        hi=1. if tv(1)<=tol else brentq(lambda p:tv(p)-tol,best.x,1)
        bounds.append([lo,hi])
    singular=np.linalg.svd(np.column_stack([f0,f1]),compute_uv=False)
    return dict(rate=float(fit.x),em=em,em_gap=float(max(em)-min(em)),min_tv=float(best.fun),bounds=bounds,
                sep_tv=float(abs(d).sum()/2),min_singular=float(singular[-1]),
                curvature=float(h@((d/(f0+fit.x*d))**2)),profile_18_20_28=[float(nll(x)-fit.fun) for x in (.18,.20,.28)],
                source_rate=float(source_rate))


def intensity(z):
    return -np.expm1(-np.exp(np.clip(z,-35,7)))


def intensity_loss(z,y):
    # Stable score in the upper tail: x/expm1(x) = x*exp(-x)/(1-exp(-x)).
    u=np.exp(np.clip(z,-35,7)); p=-np.expm1(-u)
    loss=np.where(y==1,-np.log(p),u)
    g=np.where(y==1,-u*np.exp(-u)/p,u)*((z>-35)&(z<7))
    return loss,g


def fit_intensity(x,y,g,c,initial):
    n=len(y); k=g.max()+1
    def objective(t):
        b,a=t[:-k],t[-k:]; loss,q=intensity_loss(x@b+a[g],y)
        return loss.mean()+b@b/(2*c*n),np.r_[x.T@q+b/c,np.bincount(g,weights=q,minlength=k)]/n
    result=minimize(objective,initial,jac=True,method='L-BFGS-B',options={'maxiter':450,'gtol':1e-7,'ftol':1e-12})
    if max(abs(result.jac))>1e-5: raise RuntimeError(f'cloglog no converge: {result.message}')
    return result.x[:-k],result.x[-k:]
