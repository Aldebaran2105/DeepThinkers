import numpy as np
import pandas as pd
import pytest

from tadq.data import CATS, DATE, ID, LOT, VALUE, Y, lots_for, read_frame
from tadq.delivery import counts, fit_v6, scores, validate_csv
from tadq.research.competitive import mixture_median, robust_location, train_aggregate
from tadq.research.regime import fit_shared


def test_model_invariance_and_schema(tmp_path):
    rng=np.random.default_rng(123)
    fields=('balance',*CATS)
    frame=pd.DataFrame({'balance':rng.normal(size=120), **{c:['A','B']*60 for c in CATS},
                        DATE:pd.to_datetime(['2025-05-31']*60+['2025-06-30']*60),Y:rng.integers(0,2,120)})
    cfg={'C':1,'max_iter':800}
    with pytest.raises(ValueError,match='prohibidos'):
        fit_v6(frame,(*fields,ID),cfg)
    model=fit_v6(frame,fields,cfg)
    pred=frame.drop(columns=Y).assign(**{ID:[str(i) for i in range(len(frame))]})
    pred.loc[0,CATS[0]]='new'; pred.loc[1,'balance']=np.nan
    p=scores(model,pred,'v6')
    shuf=pred.sample(frac=1,random_state=1).iloc[:,::-1].assign(**{ID:'unused'})
    np.testing.assert_allclose(scores(model,shuf,'v6'),p[shuf.index],atol=1e-14)
    path=tmp_path/'in.csv'; pred.drop(columns='balance').to_csv(path,index=False)
    with pytest.raises(ValueError,match='Esquema'):
        read_frame(path,fields,CATS,False)


def test_rounding_and_independent_submission_check(tmp_path):
    frame=pd.DataFrame({ID:['a','b','c']})
    mapping=pd.DataFrame({ID:['c','b','a'],LOT:['J','A','Z']})
    template=pd.DataFrame({LOT:['Z','A','J'],VALUE:[0]*3})
    p=np.full(3,.5)
    first=counts(p,lots_for(frame,mapping,template),template[LOT])
    invert=template.iloc[::-1]
    second=counts(p,lots_for(frame,mapping,invert),invert[LOT])
    assert first.sum()==2 and np.array_equal(first,second[::-1])
    paths=[tmp_path/f'{n}.csv' for n in ('out','template','map')]
    for a,b in zip([template.assign(**{VALUE:first}),template,mapping],paths): a.to_csv(b,index=False)
    validate_csv(*paths)
    paths[0].write_text(f'{LOT},{VALUE}\nZ,NaN\nA,1\nJ,1\n')
    with pytest.raises(ValueError,match='Conteo'): validate_csv(*paths)


def test_objective_gradient_and_conditional_median(monkeypatch):
    import tadq.research.competitive as mod
    from scipy.optimize import check_grad, minimize
    rng=np.random.default_rng(3)
    x=rng.normal(size=(100,3)); y=rng.integers(0,2,100); g=np.repeat([0,1],50)
    b,o=fit_shared(x,y,g)
    def checked(f, x0, **kw):
        assert check_grad(lambda z:f(z)[0],lambda z:f(z)[1],x0)<1e-6
        u=np.arange(len(x0))+1.
        delta=1e-6
        np.testing.assert_allclose(kw['hessp'](x0,u),(f(x0+delta*u)[1]-f(x0-delta*u)[1])/(2*delta),
                                   atol=1e-7)
        return minimize(f,x0,**kw)
    monkeypatch.setattr(mod,'minimize',checked)
    b,o=train_aggregate(x,y,g,b,o,dict(aggregate_gamma=1,aggregate_batch=10,aggregate_draws=3),2026)
    assert np.isfinite(b).all() and np.isfinite(o).all()
    np.testing.assert_array_equal(mixture_median(np.full(100,.3),g,2,[.2],[1]),[10,10])
    assert robust_location([.2],.12)==pytest.approx(.2)
