"""Continuous conditional prior shift with stable posterior odds."""
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, logit


def objective(theta, z, llr, center, anchor, k, ridge):
    u = z @ theta
    p, q = expit(u), expit(u+llr)
    e = p.mean()-anchor
    d = theta[1:]-center[1:]
    val = np.mean(np.logaddexp(0,u)-np.logaddexp(0,u+llr)) + ridge*(d@d)/2 + k*e**2/2
    jac = z.T @ (p-q+k*e*p*(1-p)) / len(z)
    jac[1:] += ridge*d
    return float(val),jac


def solve(z, llr, center, anchor, k, ridge):
    """Direct likelihood optimization; report spread across fixed starts."""
    fits=[]
    for r in (.10,.30,.60):
        t=center.copy(); t[0]=logit(r)
        f=minimize(objective,t,args=(z,llr,center,anchor,k,ridge),jac=True,method='L-BFGS-B',
                   bounds=[(-9,9)]+[(-5,5)]*(len(t)-1),options={'gtol':1e-8,'maxiter':150,'ftol':1e-13})
        fits.append((f.fun,f.x,bool(f.success)))
    best=min(fits,key=lambda a:a[0]); rates=[float(expit(z@f[1]).mean()) for f in fits]
    p=expit(z@best[1]); q=expit(z@best[1]+llr)
    curv=np.mean(p*(1-p)-q*(1-q))
    return p, dict(rate=float(p.mean()), objective=float(best[0]),starts=rates,spread=max(rates)-min(rates),
                   converged=sum(f[2] for f in fits),intercept_curvature=float(curv),
                   prior_posterior_gap=float(q.mean()-p.mean()))


def em(z, llr, theta, ridge, steps=100):
    """Classic E-step and soft-label logistic M-step, slope ridge to a fixed center."""
    center=theta.copy(); converged=False
    for i in range(steps):
        q=expit(z@theta+llr)
        def soft(t):
            u=z@t; d=t[1:]-center[1:]
            val=np.mean(np.logaddexp(0,u)-q*u)+ridge*(d@d)/2
            grad=z.T@(expit(u)-q)/len(q); grad[1:]+=ridge*d
            return val,grad
        f=minimize(soft,theta,jac=True,method='L-BFGS-B',options={'gtol':2e-7,'maxiter':30,'ftol':1e-11})
        change=np.max(np.abs(f.x-theta)); theta=f.x
        if change<2e-5:
            converged=True; break
    return float(expit(z@theta).mean()),converged,i+1
