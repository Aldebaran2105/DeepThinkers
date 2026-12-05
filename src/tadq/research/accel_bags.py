"""Compact order-invariant quantifiers using explicit batched gradients."""
import numpy as np
from scipy.special import expit


def draw(rng, arrays, bags, size, bounds):
    """Bags from one source domain each; classes drawn with replacement."""
    u = rng.integers(len(arrays),size=bags)
    p = rng.uniform(*bounds,size=bags)
    target = rng.random((bags,size)) < p[:,None]
    x = np.empty((bags,size,arrays[0][0].shape[1]),dtype=np.float32)
    for m,(neg,pos) in enumerate(arrays):
        for j, pool in enumerate((neg,pos)):
            mask=(u==m)[:,None] & (target==bool(j))
            x[mask]=pool[rng.integers(len(pool),size=mask.sum())]
    return x,target.mean(axis=1)


class DeepSet:
    def __init__(self, dim, width, seed, learned):
        rng=np.random.default_rng(seed); self.learned=learned
        self.weights=[(rng.normal(size=(dim,width))*.6/np.sqrt(dim)).astype('f'),np.zeros(width,'f'),
                      (rng.normal(size=(width if learned else dim,width))*.4/np.sqrt(width)).astype('f'),np.zeros(width,'f'),
                      np.zeros(width,'f'),np.array(-1.1,'f')]

    def predict(self, x):
        w,b,h,c,v,d=self.weights
        z=np.tanh(x@w+b) if self.learned else x
        f=z.mean(axis=-2); o=np.tanh(f@h+c)
        return expit(o@v+d)

    def loss_grad(self, x, y):
        w,b,h,c,v,d=self.weights
        z=np.tanh(x@w+b) if self.learned else x
        pooled=z.mean(axis=1); a=np.tanh(pooled@h+c); raw=a@v+d; p=expit(raw)
        dl=(p-y).astype('f')/len(y); da=dl[:,None]*v*(1-a*a)
        if self.learned:
            dz=(da@h.T)[:,None,:]*(1-z*z)/x.shape[1]
            dw=x.reshape(-1,x.shape[-1]).T@dz.reshape(-1,z.shape[-1]); db=dz.sum(axis=(0,1))
        else:
            dw=np.zeros_like(w); db=np.zeros_like(b)
        return float(np.mean(np.logaddexp(0,raw)-y*raw)),[dw,db,pooled.T@da,da.sum(axis=0),a.T@dl,dl.sum()]

    def fit(self, arrays, cfg, seed):
        rng=np.random.default_rng(seed); m=[np.zeros_like(w) for w in self.weights]; v=[a.copy() for a in m]
        for i in range(1,cfg['steps']+1):
            x,y=draw(rng,arrays,cfg['batch_bags'],cfg['bag_size'],cfg['simulated_rate_bounds']); _,g=self.loss_grad(x,y)
            for j, (w, grad) in enumerate(zip(self.weights,g)):
                m[j]=.9*m[j]+.1*grad; v[j]=.999*v[j]+.001*grad**2
                w -= cfg['learning_rate']*(m[j]/(1-.9**i))/(np.sqrt(v[j]/(1-.999**i))+1e-7)
