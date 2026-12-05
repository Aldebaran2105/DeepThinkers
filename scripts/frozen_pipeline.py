"""Reentrenamiento e inferencia local de un candidato congelado. No usa Kaggle."""
import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from tadq.benchmark import FAMILIES
from tadq.data import CATS, DATE, LOT, VALUE, Y, load_competition, lots_for, read_frame, require, sha
from tadq.evaluation import aggregate, historical, reconcile, round_counts
from tadq.models import fit_model, inputs, predict


def train(args):
    run = json.loads(args.selection.read_text(encoding='utf-8'))
    require(run['stage'] == 'dev' and bool(run['selected']), 'Se requiere una selección de desarrollo')
    require(all(sha(args.data / n) == run['fingerprints'][n]
                for n in ('entrenamiento.csv', 'diccionario.xlsx')), 'Train o diccionario distinto')
    source = Path(__file__).resolve().parents[1] / 'src/tadq'
    require(all(sha(source / n) == h for n, h in run['source_hashes'].items()), 'Código distinto al benchmark')
    cfg = run['config']
    train, _, features, _ = load_competition(args.data, cfg['competition'])
    target = pd.Period(args.target_month, freq='M')
    train = train[train[DATE].dt.to_period('M') < target - args.embargo]
    require(not train.empty, 'No hay datos históricos permitidos')
    selected = run['selected']
    baselines = historical(train, cfg['recency_decay'])
    families = ([n for n in FAMILIES if f'_{n}_PCC' in selected] if selected.startswith(('E001', 'E002', 'E003'))
                else list(FAMILIES) if selected.startswith(('E004', 'E016')) else [])
    models = {n: fit_model(n, inputs(train, features), train[Y], CATS, cfg) for n in families}
    bundle = dict(features=features, models=models, selected=selected, baselines=baselines,
                  target_month=str(target), embargo=args.embargo, config=cfg,
                  selection_sha=sha(args.selection), last_train=str(train[DATE].max().date()))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('xb') as out:
        joblib.dump(bundle, out)


def count(bundle, frame, labels, k):
    kind = bundle['selected']
    x = inputs(frame, bundle['features'])
    if kind.startswith('E000_'):
        p = np.full(len(x), bundle['baselines'][kind.removeprefix('E000_')])
    else:
        p = np.mean([predict(model, vocab, name, x, CATS)
                     for name, (model, vocab) in bundle['models'].items()], axis=0)
        if kind.startswith('E016_median_l'):
            p = reconcile(p, bundle['baselines']['median'], float(kind.removeprefix('E016_median_l')))
    return round_counts(aggregate(p, labels, k), np.bincount(labels, minlength=k))


def inference(args):
    # joblib is only for trusted, locally produced artifacts.
    bundle = joblib.load(args.artifact)
    frame = read_frame(args.input, bundle['features'], CATS, False)
    require(frame[DATE].dt.strftime('%Y-%m').eq(bundle['target_month']).all(), 'Corte incompatible con el artefacto')
    template = pd.read_csv(args.template, dtype={LOT: 'string'})
    mapping = pd.read_csv(args.lot_map, dtype='string')
    expected = bundle['config']['competition'] if args.competition else None
    labels = lots_for(frame, mapping, template, expected)
    template[VALUE] = count(bundle, frame, labels, len(template))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    template.to_csv(args.output, mode='x', index=False)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    actions = p.add_subparsers(dest='action', required=True)
    t = actions.add_parser('train')
    t.add_argument('--selection', required=True, type=Path)
    t.add_argument('--data', default=Path('datos'), type=Path)
    t.add_argument('--target-month', required=True, help='Mes del corte a puntuar (no el mes del desembolso)')
    t.add_argument('--embargo', type=int, required=True, choices=[0, 1])
    t.add_argument('--output', type=Path, required=True)
    s = actions.add_parser('predict')
    for param in ('artifact', 'input', 'lot-map', 'template', 'output'):
        s.add_argument('--' + param, type=Path, required=True)
    s.add_argument('--competition', action='store_true')
    args = p.parse_args()
    if args.output.exists():
        p.error('La salida ya existe')
    (train if args.action == 'train' else inference)(args)
