"""Frozen experimental Reto 3 delivery; no submission or tuning."""
import argparse
import json
from importlib.metadata import version
from pathlib import Path

from nonlinear_fe import CONFIGS, DATA, DATE, PARAMS, ROUNDS, Y, expit, lgb, np, pd, profile, reconcile, sha, threadpool_limits
from ensfinal_independent import fit, infer
from loop_watch import FROZEN
from tadq.data import CATS, LOT, VALUE, load_competition
from tadq.delivery import counts, validate_csv

ROOT = Path('artifacts/fe50_reproduction')
LOCK = ROOT/'lock.json'
NAME = 'DeepThinkers_EBM_LightGBM_FE_50_50.csv'
TEMPLATE = DATA/'plantilla_envio_reto3.csv'
MAP = DATA/'mapa_lotes_reto3.csv'
HIST = Path('experiments/last_optimization/run/manifest.json')
SEG = Path('configs/final_predictive_attack/seg_cap.json')
PACKAGES = ('lightgbm','numpy','scipy','pandas','scikit-learn','interpret-core')


def freeze():
    historical=json.loads(HIST.read_text())
    assert historical['weight_ebm']==historical['weight_fixed_effects']==.5
    pins=json.loads(SEG.read_text())['sha256'] | historical['hashes'] | FROZEN
    assert all(sha(Path(p))==h for p,h in pins.items())
    files=[Path(__file__),HIST,SEG,Path('scripts/nonlinear_fe.py'),Path('scripts/ensfinal_independent.py'),
           DATA/'entrenamiento.csv', DATA/'prueba.csv', DATA/'diccionario.xlsx', TEMPLATE, MAP,*CONFIGS]
    ROOT.mkdir(parents=True,exist_ok=True)
    lock=dict(weights=[.5,.5], macro='ebm_cap', rounds=ROUNDS, params=PARAMS, ebm_threads=1,
              packages={p:version(p) for p in PACKAGES}, sha256=pins|{p.as_posix():sha(p) for p in files})
    with LOCK.open('x',encoding='utf-8') as f: json.dump(lock,f,indent=2)


def run(out):
    lock=json.loads(LOCK.read_text()); assert lock['weights']==[.5,.5] and lock['macro']=='ebm_cap'
    assert lock['rounds']==ROUNDS and lock['params']==PARAMS
    assert all(version(p)==v for p,v in lock['packages'].items())
    assert all(sha(Path(p))==h for p,h in lock['sha256'].items())
    screen,v7,fr,views,ebm,_=[json.loads(p.read_text()) for p in CONFIGS]
    ebm['threads']=lock['ebm_threads']
    tr,te,fields,lots=load_competition(DATA,fr['competition'])
    periods=tr[DATE].dt.strftime('%Y-%m'); history=sorted(periods.unique())
    assert history==['2025-05','2025-06','2025-07','2025-08'] and te[DATE].dt.strftime('%Y-%m').eq('2025-09').all()
    train=tr[list(fields)].copy(); target=te[list(fields)]
    levels={c:pd.Index(train[c].dropna().unique()).sort_values() for c in CATS}
    def prep(df):
        for c, categories in levels.items(): df[c]=pd.Categorical(df[c],categories=categories)
        return df
    y=tr[Y].to_numpy(float); g=periods.to_numpy()
    cells=[(i,y[i].mean()) for m in history if len(i:=np.flatnonzero(g==m))]
    def objective(z,_):
        p,d=profile(z,y,cells)
        return d,np.maximum(p*(1-p),1e-8)
    b=fit(tr[[DATE,Y,*fields]],fields,v7,views['views'],ebm,fr['seed'])
    model=lgb.train(PARAMS|{'objective':objective},lgb.Dataset(prep(train),label=y,categorical_feature=list(CATS),params=PARAMS),num_boost_round=ROUNDS)
    p=infer(b,target,screen)[0]['ebm_cap']; rate=float(p.mean())
    fe=reconcile(expit(model.predict(prep(target.copy()),raw_score=True)),rate,1)
    q=.5*(p+fe)
    assert np.isfinite(q).all() and ((q>=0)&(q<=1)).all()
    np.testing.assert_allclose(q.mean(),rate,rtol=0,atol=1e-12)
    sheet=pd.read_csv(TEMPLATE,dtype={LOT:'string'}); assert len(sheet)==20
    base=counts(p,lots,sheet[LOT]); result=counts(q,lots,sheet[LOT]); assert result.sum()==base.sum()==13524
    champion=next(Path(p) for p in FROZEN if 'Mediana_Acotada' in p)
    np.testing.assert_array_equal(base,pd.read_csv(champion)[VALUE])
    out.mkdir(parents=True); dest=out/NAME
    sheet.assign(**{VALUE:result}).to_csv(dest,mode='x',index=False,lineterminator='\n')
    validate_csv(dest,TEMPLATE,MAP)
    (out/'manifest.json').write_text(json.dumps(dict(sha256=sha(dest),lock_sha256=sha(LOCK),total=int(result.sum()),rate=rate,changed_lots=int((result!=base).sum())),indent=2))
    print(dest,sha(dest),'total',int(result.sum()),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    group=p.add_mutually_exclusive_group(required=True); group.add_argument('--freeze',action='store_true'); group.add_argument('--out',type=Path)
    a=p.parse_args()
    with threadpool_limits(limits=3):
        if a.freeze: freeze()
        else: run(a.out)
