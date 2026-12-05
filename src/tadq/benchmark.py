import argparse
import json
import platform
import subprocess
from datetime import datetime, timezone, timedelta
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from .data import CATS, DATE, Y, load_competition, sha, verify_private_git
from .evaluation import historical, metrics, partitions, reconcile, splits
from .models import fit_model, inputs, predict

FAMILIES = ('logistic', 'catboost', 'lightgbm')


def evaluate_fold(fit, val, features, cfg, extended):
    y = val[Y].to_numpy()
    k = cfg['competition']['lots']
    parts = list(partitions(len(val), k, cfg['partition_seeds']))
    anchors = historical(fit, cfg['recency_decay'])
    out, scores, timings, extras = {}, {}, {}, {}

    def record(name, p, probability=True):
        out[name] = metrics(y, p, parts, k, probability)

    for kind, rate in anchors.items():
        record(f'E000_{kind}', np.full(len(y), rate))

    for name, mode, label in [(f, 'raw', f'E00{i}_{f}_PCC') for i, f in enumerate(FAMILIES, 1)] + (
        [('logistic', 'financial', 'E006_financial'), ('logistic', 'no_proxy', 'E007_no_proxy'),
         ('logistic', 'no_demographics', 'E007_no_demographics')] if extended else []
    ):
        x, target_x = inputs(fit, features, mode), inputs(val, features, mode)
        t = perf_counter()
        model, vocab = fit_model(name, x, fit[Y], CATS, cfg)
        fitted = perf_counter()
        p = predict(model, vocab, name, target_x, CATS)
        timings[label] = dict(fit_s=fitted - t, predict_s=perf_counter() - fitted)
        record(label, p)
        if mode == 'raw':
            scores[name] = p
            extras[f'unknown_{name}'] = {c: int((target_x[c].notna() & ~target_x[c].isin(vocab[c])).sum()) for c in CATS}

    p = np.mean(list(scores.values()), axis=0)
    record('E004_ensemble_PCC', p)
    record('E005_ensemble_CC', (p >= 0.5).astype(float), False)
    for weight in cfg['lambdas']:
        if weight:
            record(f'E016_median_l{weight}', reconcile(p, anchors['median'], weight))
        if extended:
            record(f'E017_oracle_l{weight}', reconcile(p, y.mean(), weight))
    if extended and (ref_date := fit[DATE].max()) < val[DATE].min() and fit[DATE].nunique() >= 2:
        earlier, ref = fit[fit[DATE] < ref_date], fit[fit[DATE] == ref_date]
        model, vocab = fit_model('logistic', inputs(earlier, features), earlier[Y], CATS, cfg)
        ref_p = predict(model, vocab, 'logistic', inputs(ref, features), CATS)
        val_p = predict(model, vocab, 'logistic', inputs(val, features), CATS)
        record('E008_reference_PCC', val_p)
        # Same scoring model for reference and validation. No validation labels used in fitting.
        from scipy.special import expit, logit
        from scipy.optimize import brentq
        score = lambda v: logit(np.clip(v, 1e-12, 1 - 1e-12))
        ref_rate = ref[Y].mean()
        if 0 < ref_rate < 1:
            s = score(ref_p)
            center = logit(ref_rate)
            delta = brentq(lambda b: expit(s + b).mean() - ref_rate,
                           center - s.max() - 1, center - s.min() + 1)
            record('E008_intercept', expit(score(val_p) + delta))
        dp = val_p.mean() - ref_p.mean()
        extras['decomposition'] = dict(reference=str(ref_date.date()), delta_r=float(y.mean() - ref_rate),
                                       delta_p=float(dp), delta_e=float(y.mean() - ref_rate - dp))
    baseline = out['E000_last']['mae']
    for value in out.values():
        value['relative_gain_vs_last'] = ((baseline - value['mae']) / baseline) if baseline else None
    return dict(models=out, timings=timings, **extras)


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as out:
        json.dump(obj, out, indent=2, allow_nan=False)


def main():
    ap = argparse.ArgumentParser(description='Benchmark local; no genera envíos')
    ap.add_argument('--config', type=Path, default=Path('configs/frozen.json'))
    ap.add_argument('--data', type=Path, default=Path('datos'))
    ap.add_argument('--protocol', choices=['rolling', 'embargo', 'lomo'], default='rolling')
    ap.add_argument('--stage', choices=['dev', 'confirm', 'transfer'], default='dev')
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--selection', type=Path)
    args = ap.parse_args()
    if args.out.exists():
        ap.error('La ruta de salida ya existe')
    if (args.protocol == 'rolling') != (args.stage != 'transfer'):
        ap.error('Rolling corresponde a dev/confirm; embargo y LOMO a transfer')
    cfg = json.loads(args.config.read_text(encoding='utf-8'))
    config_sha = sha(args.config)
    if args.stage == 'confirm':
        if not args.selection:
            ap.error('Confirmación requiere el JSON de desarrollo congelado')
        selection = json.loads(args.selection.read_text(encoding='utf-8'))
        if selection['config_sha'] != config_sha or not selection.get('selected') or selection['stage'] != 'dev':
            ap.error('Selección incompatible')
    started = perf_counter()
    verify_private_git(args.data)
    train, _, features, _ = load_competition(args.data, cfg['competition'])
    fingerprints = {name: sha(args.data / name) for name in ('entrenamiento.csv', 'prueba.csv',
                    'mapa_lotes_reto3.csv', 'diccionario.xlsx', 'plantilla_envio_reto3.csv')}
    if args.stage == 'confirm' and fingerprints != selection['fingerprints']:
        ap.error('Datos distintos de desarrollo')
    if args.stage == 'dev':
        train = train[train[DATE] <= cfg['development_end']].copy()
    results = {}
    for month, it, iv in splits(train[DATE], args.protocol):
        fit, val = train.loc[it], train.loc[iv]
        if args.stage == 'confirm' and val[DATE].iloc[0] != pd.Timestamp(cfg['confirmation']):
            continue
        out = evaluate_fold(fit, val, features, cfg, extended=args.protocol == 'rolling')
        results[month] = dict(fit_dates=sorted(fit[DATE].dt.strftime('%Y-%m-%d').unique()), **out)
        print(month, {n: round(v['mae'], 2) for n, v in out['models'].items()}, flush=True)
    if not results:
        ap.error('No hay folds evaluables')
    summary = {}
    for name in set.intersection(*(set(r['models']) for r in results.values())):
        values = [r['models'][name]['mae'] for r in results.values()]
        summary[name] = dict(mean=float(np.mean(values)), worst=max(values),
                             J=float(np.mean(values) + cfg['beta'] * max(values)))
    eligible = {n for n in summary if n.startswith(('E000', 'E001', 'E002', 'E003', 'E004', 'E016'))}
    # Freeze selection to this set; exploratory ablations, CC and oracles are ineligible.
    selected = min(eligible, key=lambda n: (summary[n]['J'], n)) if args.stage == 'dev' else (
        selection['selected'] if args.stage == 'confirm' else None)
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    source_hashes = {p.name: sha(p) for p in sorted(Path(__file__).parent.glob('*.py'))}
    if args.stage == 'confirm' and source_hashes != selection['source_hashes']:
        ap.error('Código distinto de desarrollo')
    obj = dict(protocol=args.protocol, stage=args.stage, at=datetime.now(timezone(timedelta(hours=-5))).isoformat(),
               config=cfg, config_sha=config_sha, fingerprints=fingerprints, python=platform.python_version(),
               commit=commit, source_hashes=source_hashes, results=results, summary=summary, selected=selected,
               wall_s=perf_counter() - started)
    save(args.out, obj)
    print('selected:', selected, 'elapsed:', round(obj['wall_s'], 1), flush=True)


if __name__ == '__main__':
    main()
