"""Compare each leave-one-family-out arm against E on matched partitions."""
from pathlib import Path
import json

import numpy as np
import pandas as pd

from tadq.data import sha


if __name__ == '__main__':
    root = Path('experiments/final_feature_fusion/c_full')
    pins = json.loads((root/'manifest.json').read_text())
    assert all(sha(Path(p)) == h for p, h in pins.items())
    r = pd.read_csv(root/'paired.csv').query("method in ['financial','indicators','percentiles','robust']")
    keys = ['mode','method','protocol','month']
    f = r.groupby(keys).delta_e.agg(delta_e='mean', sd='std', n='size').reset_index()
    assert len(f)==40 and f.n.eq(128).all()
    f['mc95_halfwidth'] = 1.96*f.sd/np.sqrt(f.n)
    f.drop(columns=['sd']).to_csv(root/'matched_against_e.csv',index=False,mode='x')
    print(f.query("mode=='operational'")[keys+['delta_e','mc95_halfwidth']].round(5).to_string(index=False))
