"""Pure fixed-effects LightGBM with the already reproduced champion macro."""
import argparse
import json
from pathlib import Path
from importlib.metadata import version

from deliver_fe50 import CONFIGS, DATA, DATE, MAP, TEMPLATE, Y, CATS, LOT, VALUE, FROZEN, PACKAGES, PARAMS, ROUNDS, counts, expit, lgb, load_competition, np, pd, profile, reconcile, sha, threadpool_limits, validate_csv
from deliver_fe50 import ROOT as FE50

ROOT = Path('artifacts/fe_reproduction')
LOCK = ROOT/'lock.json'
NAME = 'DeepThinkers_LightGBM_FE_RFF.csv'


def freeze():
    previous = FE50/'lock.json'
    lock = json.loads(previous.read_text())
    assert lock['macro']=='ebm_cap' and lock['rounds']==ROUNDS and lock['params']==PARAMS
    assert all(version(p)==lock['packages'][p] for p in PACKAGES)
    assert all(sha(Path(p))==h for p,h in lock['sha256'].items())
    files=[FE50/k/'manifest.json' for k in ('a','b')]
    a,b=[json.loads(p.read_text()) for p in files]
    assert a==b and a['lock_sha256']==sha(previous) and a['total']==13524
    copies=[next(p.parent.glob('*.csv')) for p in files]
    assert all(sha(p)==a['sha256'] for p in copies)
    ROOT.mkdir(parents=True,exist_ok=True)
    pins=lock['sha256']|{p.as_posix():sha(p) for p in [Path(__file__),previous,*files,*copies]}
    with LOCK.open('x') as f:
        json.dump(dict(method='lgb_fixed_effects',macro='ebm_cap',rate=a['rate'],total=a['total'],rounds=ROUNDS,params=PARAMS,
                       packages=lock['packages'],sha256=pins),f,indent=2)


def run(out):
    lock=json.loads(LOCK.read_text())
    assert lock['method']=='lgb_fixed_effects' and lock['rounds']==ROUNDS and lock['params']==PARAMS
    assert all(version(p)==v for p,v in lock['packages'].items())
    assert all(sha(Path(p))==v for p,v in lock['sha256'].items())
    fr=json.loads(CONFIGS[2].read_text()); tr,te,fields,lots=load_competition(DATA,fr['competition'])
    period=tr[DATE].dt.strftime('%Y-%m'); months=sorted(period.unique())
    assert months==['2025-05','2025-06','2025-07','2025-08'] and te[DATE].dt.strftime('%Y-%m').eq('2025-09').all()
    train=tr[list(fields)].copy(); target=te[list(fields)].copy()
    for c in CATS:
        categories=pd.Index(train[c].dropna().unique()).sort_values()
        train[c]=pd.Categorical(train[c],categories=categories)
        target[c]=pd.Categorical(target[c],categories=categories)
    y=tr[Y].to_numpy(float); g=period.to_numpy()
    cells=[(i,y[i].mean()) for month in months if len(i:=np.flatnonzero(g==month))]
    def objective(z,_):
        p,d=profile(z,y,cells)
        return d,np.maximum(p*(1-p),1e-8)
    model=lgb.train(PARAMS|{'objective':objective},lgb.Dataset(train,label=y,categorical_feature=list(CATS),params=PARAMS),num_boost_round=ROUNDS)
    p=reconcile(expit(model.predict(target,raw_score=True)),lock['rate'],1)
    assert abs(p.mean()-lock['rate'])<1e-12
    sheet=pd.read_csv(TEMPLATE,dtype={LOT:'string'}); assert len(sheet)==20
    result=counts(p,lots,sheet[LOT]); assert result.sum()==lock['total']
    out.mkdir(parents=True); dest=out/NAME
    sheet.assign(**{VALUE:result}).to_csv(dest,index=False,mode='x',lineterminator='\n')
    validate_csv(dest,TEMPLATE,MAP)
    (out/'manifest.json').write_text(json.dumps(dict(sha256=sha(dest),lock_sha256=sha(LOCK),total=int(result.sum()),rate=lock['rate']),indent=2))
    print(dest,sha(dest),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True); group.add_argument('--freeze',action='store_true'); group.add_argument('--out',type=Path)
    args=parser.parse_args()
    with threadpool_limits(limits=3):
        if args.freeze: freeze()
        else: run(args.out)
