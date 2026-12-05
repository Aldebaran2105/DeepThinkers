"""Replicate experimental E (pure FE + frozen RFF), without public scores."""
import argparse
import json
from importlib.metadata import version
from pathlib import Path

from deliver_fe import LOCK as FE_LOCK
from deliver_fe50 import CONFIGS, DATA, LOT, MAP, TEMPLATE, VALUE, counts, load_competition, validate_csv
from feature_heuristics import (DATE, PARAMS, ROUNDS, ROOT as HISTORY, SEEDS, Y, categories, expit,
                                fit_fe, fit_reference, np, pd, prepare, reconcile, sha, threadpool_limits)

ROOT = Path('artifacts/feature_fe_reproduction')
LOCK = ROOT/'lock.json'
NAME = 'DeepThinkers_LightGBM_FE_Feature_RFF.csv'


def freeze():
    old = json.loads(FE_LOCK.read_text())
    assert old['macro'] == 'ebm_cap' and old['params'] == PARAMS and old['rounds'] == ROUNDS
    first, replay = HISTORY/'e', HISTORY/'e_replay'
    for k in ('paired.csv', 'proper.csv'):
        assert (first/k).read_bytes() == (replay/k).read_bytes()
    paths = [Path(__file__), FE_LOCK, first/'manifest.json', replay/'manifest.json']
    pins = old['sha256'] | {p.as_posix():sha(p) for p in paths}
    for folder in (first,replay):
        pins |= json.loads((folder/'manifest.json').read_text())['hashes']
    lock = dict(arm='e', macro='ebm_cap', rate=old['rate'], total=old['total'], rounds=ROUNDS, params=PARAMS,
                rounding='largest_remainder', weights={'fe':1.0}, reference='eligible_source_months_only',
                fallback='global if profile unsupported; NaN if no eligible reference/scale',
                seeds=list(SEEDS), packages=old['packages'], sha256=pins)
    ROOT.mkdir(parents=True, exist_ok=True)
    with LOCK.open('x', encoding='utf-8') as f:
        json.dump(lock, f, indent=2)


def run(out):
    lock = json.loads(LOCK.read_text())
    assert lock['arm']=='e' and lock['rounds']==ROUNDS and lock['params']==PARAMS and lock['macro']=='ebm_cap'
    assert all(version(p)==v for p,v in lock['packages'].items())
    assert all(sha(Path(p))==v for p,v in lock['sha256'].items())
    fr = json.loads(CONFIGS[2].read_text()); tr, te, fields, lots = load_competition(DATA, fr['competition'])
    g = tr[DATE].dt.strftime('%Y-%m').to_numpy()
    assert sorted(set(g))==['2025-05','2025-06','2025-07','2025-08'] and te[DATE].dt.strftime('%Y-%m').eq('2025-09').all()
    x = tr[list(fields)]; refs = fit_reference(x,g); levels = categories(x)
    model = fit_fe(prepare(x,levels,refs,'e'),tr[Y].to_numpy(float),g)
    raw = model.predict(prepare(te[list(fields)],levels,refs,'e'),raw_score=True)
    rate = lock['rate']; p = reconcile(expit(raw),rate,1)
    assert np.isfinite(p).all() and abs(p.mean()-rate)<1e-12
    sheet = pd.read_csv(TEMPLATE,dtype={LOT:'string'}); assert len(sheet)==20
    result = counts(p,lots,sheet[LOT]); assert result.sum()==lock['total']
    out.mkdir(parents=True); dest=out/NAME
    sheet.assign(**{VALUE:result}).to_csv(dest,mode='x',index=False,lineterminator='\n')
    validate_csv(dest,TEMPLATE,MAP)
    (out/'manifest.json').write_text(json.dumps(dict(sha256=sha(dest),lock_sha256=sha(LOCK),total=int(result.sum()),rate=rate),indent=2))
    print(dest,sha(dest),flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--freeze',action='store_true'); group.add_argument('--out',type=Path)
    a=p.parse_args()
    with threadpool_limits(limits=3):
        freeze() if a.freeze else run(a.out)
