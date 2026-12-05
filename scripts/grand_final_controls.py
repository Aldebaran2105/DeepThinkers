"""Population-level known-world controls (no financial rows)."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from grand_final_research import profile


def worlds():
    refs = np.array([[.70, .20, .10], [.20, .30, .50]])
    mix = lambda r: (1-r)*refs[0]+r*refs[1]
    tilt = np.array([.8, 1., 1.35])
    joint = np.array([.8*refs[0], .2*refs[1]])*tilt
    joint /= joint.sum()
    state = np.array([.45,.35,.20])
    world = [
        ('label_shift', .24, mix(.24)),
        ('positive_shock_visible', .31, mix(.31)),
        ('negative_shock_visible', .12, mix(.12)),
        ('covariate_shift_fixed_posterior', joint[1].sum(), joint.sum(axis=0)),
        ('state_mix_fixed_state_risk', state @ np.array([.1,.2,.45]), state),
        ('conditional_shift', .20, .95*mix(.20)+.05*np.array([0,0,1.])),
        ('invisible_A', .18, mix(.18)), ('invisible_B', .28, mix(.18)),
    ]
    for name, rates in [('persistent', [.18,.31,.31]), ('transient', [.18,.31,.18])]:
        world.extend((f'{name}_{i}', r, mix(r)) for i,r in enumerate(rates))
    grid = np.linspace(0,1,201)
    for name, actual, obs in world:
        for e in (0., .05, .15):
            loss = profile(obs, refs, grid, e)
            compatible = grid[loss < 1e-9]
            yield dict(world=name, actual=actual, contamination=e,
                       mle_first=grid[loss.argmin()] if len(compatible)==0 else compatible[0], min_deviance=loss.min(),
                       compatible_lo=min(compatible, default=np.nan), compatible_hi=max(compatible, default=np.nan))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--out', type=Path, required=True); a=p.parse_args()
    pd.DataFrame(worlds()).to_csv(a.out, index=False, mode='x')
