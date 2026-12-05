import argparse
from datetime import datetime
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
from time import perf_counter

import joblib
import pandas as pd

from tadq.data import CATS, DATE, LOT, VALUE, load_competition, lots_for, read_frame, require, sha
from tadq.delivery import counts, fit_v6, scores, validate_csv


def training(a):
    cfg = json.loads(Path('configs/t002.json').read_text())
    competition = json.loads(Path('configs/frozen.json').read_text())['competition']
    names = ['entrenamiento.csv', 'prueba.csv', 'diccionario.xlsx', 'mapa_lotes_reto3.csv',
             'plantilla_envio_reto3.csv']
    paths = [a.data / n for n in names]
    train, test, fields, labels = load_competition(a.data, competition)
    target = test[DATE].dt.to_period('M').unique()
    require(len(target) == 1, 'Prueba debe tener un solo corte')
    train = train[train[DATE].dt.to_period('M') < target[0] - a.embargo]
    require(not train.empty, 'Historia insuficiente')
    template = pd.read_csv(paths[-1], dtype={LOT: 'string'})
    outputs = [a.out / n for n in (f'{a.primary}.csv', f'{a.robust}.csv')]
    require(not any(p.exists() for p in outputs), 'CSV ya existe')
    a.artifacts.mkdir(parents=True)
    a.out.mkdir(parents=True, exist_ok=True)
    start = perf_counter()
    model = fit_v6(train, fields, cfg)
    fit_s = perf_counter() - start
    model.update(target=str(target[0]), competition=competition)
    artifact = a.artifacts / 'model.joblib'
    joblib.dump(model, artifact)
    detail = {}
    for method, path in zip(('v6', 'median'), outputs):
        start = perf_counter()
        p = scores(model, test, method)
        c = counts(p, labels, template[LOT])
        infer_s = perf_counter() - start
        template.assign(**{VALUE: c}).to_csv(path, mode='x', index=False, lineterminator='\n')
        validate_csv(path, paths[-1], paths[-2])
        detail[method] = dict(path=str(path), sha256=sha(path), prevalence=float(p.mean()),
                              total=int(c.sum()), mean=float(c.mean()), sd=float(c.std()),
                              min=int(c.min()), max=int(c.max()), counts=dict(zip(template[LOT], map(int,c))),
                              infer_s=infer_s)
    meta = dict(started_at=a.started_at, version='TADQ v6 / mediana uniforme', config=cfg,
                competition=competition, embargo=a.embargo, target=model['target'], history=model['months'],
                fit_s=fit_s, model_sha256=sha(artifact), candidates=detail,
                assumptions=['August targets supplied in competition training; ex-ante availability unverified',
                             'No external data or leaderboard'],
                code_ref=subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
                fingerprints={p.name:sha(p) for p in paths},
                source_hashes={str(p):sha(p) for p in [Path(__file__), *Path('src/tadq').rglob('*.py'),
                                                      Path('configs/frozen.json'), Path('configs/t002.json')]},
                dependencies={d:version(d) for d in ['numpy','pandas','scipy','scikit-learn','joblib','openpyxl']})
    (a.artifacts/'manifest.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
    for k,d in detail.items():
        print(k, d['total'], f"{d['prevalence']:.6%}", f"fit {fit_s:.2f}s; infer {d['infer_s']:.2f}s")


def inference(a):
    bundle = joblib.load(a.model)  # Only trusted local bundles.
    frame = read_frame(a.input, bundle['fields'], CATS, False)
    require(frame[DATE].dt.to_period('M').eq(pd.Period(bundle['target'],freq='M')).all(), 'Corte incompatible')
    template = pd.read_csv(a.template, dtype={LOT:'string'})
    labels = lots_for(frame, pd.read_csv(a.mapping, dtype='string'), template,
                      bundle['competition'] if a.competition else None)
    c = counts(scores(bundle, frame, a.method), labels, template[LOT])
    template.assign(**{VALUE:c}).to_csv(a.out, mode='x', index=False, lineterminator='\n')
    validate_csv(a.out, a.template, a.mapping)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest='command', required=True)
    t = sub.add_parser('train')
    t.add_argument('--data', type=Path, default=Path('datos'))
    t.add_argument('--out', type=Path, default=Path('submissions'))
    t.add_argument('--artifacts', type=Path, required=True)
    t.add_argument('--primary', default='t004_tadq_v6')
    t.add_argument('--robust', default='t004_median_baseline')
    t.add_argument('--embargo', type=int, choices=[0,1], default=0)
    s = sub.add_parser('predict')
    for name in ('model','input','template','mapping','out'):
        s.add_argument('--'+name, type=Path, required=True)
    s.add_argument('--method', choices=['v6','median'], required=True)
    s.add_argument('--competition', action='store_true')
    v = sub.add_parser('validate')
    for name in ('input','template','mapping'):
        v.add_argument('--'+name, type=Path, required=True)
    a = p.parse_args()
    a.started_at = datetime.now().astimezone().isoformat()
    if a.command == 'validate':
        validate_csv(a.input, a.template, a.mapping)
    else:
        (training if a.command == 'train' else inference)(a)


if __name__ == '__main__':
    main()
