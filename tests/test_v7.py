import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tadq.data import CATS, DATE, ID, Y
from tadq.research.v7 import controlled_rate, fit_models, infer, transport


def test_transport_bounds_and_median_equivalence():
    r=np.array([.17,.18,.29,.31]); moved=r+.4
    assert controlled_rate(r,moved,0,.005,.12)==pytest.approx(np.median(r))
    assert controlled_rate(r,moved,.5,.005)==pytest.approx(np.median(r)+.0025)
    z=np.linspace(-3,2,200); a=np.array([-2,-1,2.])
    assert np.median(transport(z,a))==pytest.approx(transport(z,[np.median(a)])[0])


def test_v7_schema_quality_and_invariance():
    cfg=json.loads(Path('configs/v7.json').read_text())
    rng=np.random.default_rng(2026); n=600
    nums=sorted(set(cfg['log_fields'])|{c for group in cfg['interactions'] for c in group})
    f=pd.DataFrame({**{c:rng.lognormal(2,.3,n) for c in nums}, **{c:['A','B']*(n//2) for c in CATS},
                    DATE:pd.to_datetime(['2025-05-31']*300+['2025-06-30']*300),Y:rng.binomial(1,.2,n)})
    fields=nums+list(CATS); b=fit_models(f,fields,cfg)
    target=f.loc[:199,fields].assign(**{ID:range(200)})
    prob, quality=infer(b,target,'v7_full')
    assert quality['weight']==1 and ((prob>0)&(prob<1)).all()
    shuffled=target.sample(frac=1,random_state=12).iloc[:,::-1].assign(**{ID:'ignored'})
    np.testing.assert_allclose(infer(b,shuffled,'v7_full')[0],prob[shuffled.index],atol=1e-12)
    masked=target.assign(INGRESO=np.nan)
    p,q=infer(b,masked,'v7_full')
    assert q['weight']==0 and 'excess_missing' in q['reasons']
    np.testing.assert_array_equal(p,np.full(len(masked),np.median(b['rates'])))
    half=target.copy();half.loc[:24,'INGRESO']=np.nan
    assert 0<infer(b,half,'v7_full')[1]['weight']<1
    scale=infer(b,target.assign(INGRESO=target.INGRESO*100),'v7_full')[1]
    assert scale['weight']==0 and 'scale_and_support' in scale['reasons']
    with pytest.raises(ValueError,match='Esquema'):
        infer(b,target.drop(columns='INGRESO'),'v7_full')
