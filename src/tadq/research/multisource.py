"""Source-specific moment mixtures. Inputs contain no target labels."""
import numpy as np
from scipy.optimize import linprog, minimize_scalar


def project(pair,t):
    a,b=pair; d=b-a; den=d@d
    raw=(t-a)@d/den if den>1e-14 else np.nan
    return float(np.clip(raw,0,1)),float(raw)


def robust_weights(mu,scale):
    """Joint class-pair medoid distances, downweighted with a fixed Huber weight."""
    x=mu.reshape(len(mu),-1); dst=np.linalg.norm(x[:,None]-x[None,:],axis=2)
    # Average tied medoids: independent of source order, including exactly two months.
    total=dst.sum(axis=1); idx=np.isclose(total,total.min(),rtol=1e-10,atol=1e-12)
    center=x[idx].mean(axis=0); d=np.linalg.norm(x-center,axis=1)
    radius=scale*np.linalg.norm(np.diff(mu.mean(axis=0),axis=0))
    w=np.minimum(1,max(radius,1e-10)/np.maximum(d,1e-10)); return w/w.sum()


def nuisance(mu,t,ratio,mode='shared'):
    pair=mu.mean(axis=0); d=pair[1]-pair[0]; offset=t-pair[0]; centered=mu-pair
    if mode=='shared': u=centered.mean(axis=1).T
    else: u=np.column_stack([centered[:,0].T,centered[:,1].T])
    # Ridge on historical deviation coefficients, not a freely re-scaled orthonormal basis.
    lam=ratio*max(np.linalg.norm(u,ord=2)**2,1e-14)
    def q(r):
        a=u if mode=='shared' else u*np.repeat([1-r,r],len(mu))
        e=offset-r*d
        return max(0.,float(e@e-(a.T@e)@np.linalg.solve(a.T@a+lam*np.eye(a.shape[1]),a.T@e)))
    grid=np.linspace(0,1,101); vals=np.array([q(r) for r in grid]); i=vals.argmin()
    fit=minimize_scalar(q,bounds=(grid[max(0,i-1)],grid[min(100,i+1)]),method='bounded')
    r=min([0.,1.,float(fit.x)],key=q)
    return r,grid,vals


def hull_profile(mu,t,tolerance):
    """Free source weights by class: sharp prevalence range in an L-infinity moment tube."""
    a=np.column_stack([mu[:,0].T,mu[:,1].T]); n=a.shape[1]; ones=np.ones((1,n))
    q=np.r_[np.zeros(n//2),np.ones(n//2)]; constraints=np.r_[a,-a]; rhs=np.r_[t,-t]
    fit=linprog(np.r_[np.zeros(n),1],A_ub=np.c_[constraints,-np.ones(len(rhs))],b_ub=rhs,
                A_eq=np.c_[ones,0.],b_eq=[1],method='highs')
    if not fit.success: raise RuntimeError(fit.message)
    best=float(fit.x[-1]); bounds=[]
    for s in (1,-1):
        out=linprog(s*q,A_ub=constraints,b_ub=rhs+best+tolerance,A_eq=ones,b_eq=[1],method='highs')
        if not out.success: raise RuntimeError(out.message)
        bounds.append(float(q@out.x))
    return best,bounds
