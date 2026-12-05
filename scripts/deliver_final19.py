"""Freeze one historically supported Final19 arm; reproduce locally only."""
import argparse
import json
from importlib.metadata import version
from pathlib import Path

from deliver_feature_fe import LOCK as PREVIOUS
from deliver_fe50 import LOT, MAP, TEMPLATE, VALUE, counts, load_competition, validate_csv
from final19 import BAG, CAT, CONFIGS, DATA, DATE, ROOT as HISTORY, SEEDS, SHRINK, np, pd, reconcile, sha, threadpool_limits, train

ROOT = Path('artifacts/final19_reproduction')
NAMES = dict(a='EBM_Features', b='LightGBM_FE_Bagging', c='CatBoost_Features')


def freeze(arm, method, lock, authorized_experimental=False):
    source = HISTORY/arm
    hist = json.loads((source/'manifest.json').read_text())
    assert hist['arm']==arm
    old = json.loads(PREVIOUS.read_text())
    f = pd.read_csv(source/'folds.csv').query("mode=='operational' and method==@method")
    assert len(f)==5 and np.isfinite(f.delta_e).all()
    if authorized_experimental:
        assert method=='new'
    else:
        assert (f.delta_e < -1e-12).sum()>=3
        normal = f.query("protocol=='rolling' and month!='2025-07'")
        assert len(normal)==2 and normal.delta_e.mean() < -1e-12
        assert f.query("protocol=='rolling'").delta_e.mean() < -1e-12
        assert f.query("protocol=='embargo'").delta_e.mean() <= .02
    assert method=='new' or arm=='c' and method=='cat_e50'
    assert old['arm']=='e'
    pins = old['sha256'] | hist['hashes'] | {p.as_posix():sha(p) for p in (PREVIOUS,Path(__file__),source/'manifest.json')}
    assert all(sha(Path(p))==v for p,v in pins.items())
    lock.parent.mkdir(parents=True,exist_ok=True)
    recipe = dict(arm=arm, method=method, rate=old['rate'], total=old['total'], macro='ebm_cap',
        authorized_experimental=authorized_experimental,
        rounding='largest_remainder', references='eligible_source_months_only', seeds=list(SEEDS),
        bag_seeds=list(BAG), cat=CAT, offset_shrink=SHRINK,
        packages=old['packages']|hist['versions'], sha256=pins)
    with lock.open('x',encoding='utf-8') as f:
        json.dump(recipe,f,indent=2)


def run(arm, method, lock, out):
    conf = json.loads(lock.read_text())
    assert (conf['arm'],conf['method'],conf['macro'])==(arm,method,'ebm_cap')
    assert all(version(p)==v for p,v in conf['packages'].items())
    assert all(sha(Path(p))==v for p,v in conf['sha256'].items())
    fr = json.loads(CONFIGS[2].read_text()); tr, te, fields, lots = load_competition(DATA,fr['competition'])
    assert set(tr[DATE].dt.strftime('%Y-%m'))=={'2025-05','2025-06','2025-07','2025-08'}
    assert te[DATE].dt.strftime('%Y-%m').eq('2025-09').all()
    rate = conf['rate']; p = reconcile(train(arm,tr,fields)(te[list(fields)]),rate,1)
    if method=='cat_e50':
        from feature_heuristics import categories, expit, fit_fe, fit_reference, prepare, Y
        x = tr[list(fields)]; g = tr[DATE].dt.strftime('%Y-%m').to_numpy()
        refs = fit_reference(x,g); lev = categories(x)
        model = fit_fe(prepare(x,lev,refs,'e'), tr[Y].to_numpy(float),g)
        q = reconcile(expit(model.predict(prepare(te[list(fields)],lev,refs,'e'),raw_score=True)),rate,1)
        p = (p+q)/2
    assert np.isfinite(p).all() and ((p>=0)&(p<=1)).all() and abs(p.mean()-rate)<1e-12
    sheet = pd.read_csv(TEMPLATE,dtype={LOT:'string'}); assert len(sheet)==20
    result = counts(p,lots,sheet[LOT]); assert result.sum()==conf['total']
    out.mkdir(parents=True)
    name = NAMES[arm] if method=='new' else 'CatBoost_LightGBM_FE_Feature_50_50'
    dest = out/f'DeepThinkers_{name}_RFF.csv'
    sheet.assign(**{VALUE:result}).to_csv(dest,index=False,mode='x',lineterminator='\n')
    validate_csv(dest,TEMPLATE,MAP)
    (out/'manifest.json').write_text(json.dumps(dict(sha256=sha(dest),lock_sha256=sha(lock),total=int(result.sum())),indent=2))
    print(dest,sha(dest),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('arm',choices='abc')
    p.add_argument('--method',choices=('new','cat_e50'),default='new')
    p.add_argument('--authorized-experimental',action='store_true',help='Freeze a pure arm with explicit export authorization, without promotion')
    op=p.add_mutually_exclusive_group(required=True); op.add_argument('--freeze',action='store_true'); op.add_argument('--out',type=Path)
    a=p.parse_args(); lock=ROOT/f'{a.arm}_{a.method}'/'lock.json'
    with threadpool_limits(limits=3):
        freeze(a.arm,a.method,lock,a.authorized_experimental) if a.freeze else run(a.arm,a.method,lock,a.out)
