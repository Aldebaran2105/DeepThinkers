"""Summarize completed local arms; no fits or destination access."""
from pathlib import Path
import argparse
import json

import numpy as np
import pandas as pd

from tadq.data import sha


def run(arms):
    root = Path('experiments/feature_heuristics')
    frames = []
    for arm in arms:
        folder = root/arm
        manifest = json.loads((folder/'manifest.json').read_text())
        assert manifest['arm'] == arm
        assert all(sha(Path(p)) == s for p,s in manifest['hashes'].items())
        f = pd.read_csv(folder/'paired.csv')
        assert len(f) == 5*128*2*5
        frames.append(f if not frames else f[f.method.isin([arm, arm+'50'])])
    r = pd.concat(frames, ignore_index=True)
    r['win'] = r.delta < -1e-12
    r['loss'] = r.delta > 1e-12
    fold = r.groupby(['mode','protocol','month','method']).agg(
        mae14=('mae14','mean'),mae20=('mae20','mean'),delta=('delta','mean'),
        mc95_halfwidth=('delta',lambda x:1.96*x.std()/np.sqrt(len(x))),
        wins=('win','sum'),losses=('loss','sum')).reset_index()
    fold.to_csv(root/f'folds_{arms}.csv',index=False,mode='x')
    s = pd.concat([fold.assign(block=fold.protocol),fold.query("protocol=='rolling' and month!='2025-07'").assign(block='normal')])
    s = s.groupby(['mode','method','block'])[['mae14','mae20','delta']].mean()
    s.to_csv(root/f'summary_{arms}.csv',mode='x')
    print(s.loc['operational'].unstack('block').round(5).to_string())
    print(fold.query("mode=='operational'").pivot(index='method',columns=['protocol','month'],values='delta').round(5).to_string())


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('arms', nargs='?', default='bcde')
    run(p.parse_args().arms)
