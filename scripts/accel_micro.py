"""Run the frozen May–August historical micro benchmark; aggregate output only."""
import argparse
import json
import os
import platform
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter


CONFIG = Path('configs/acceleration/micro.json')
OUT = Path('experiments/acceleration/micro')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def atomic_write(path, text):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    tmp.replace(path)


def write_json(path, obj):
    atomic_write(path, json.dumps(obj, indent=2, allow_nan=False) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    cfg = read_json(CONFIG)
    threads = cfg['threads']
    if threads not in (3, 4):
        raise ValueError('Presupuesto de hilos inválido')
    for key in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'BLIS_NUM_THREADS',
                'NUMEXPR_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
        os.environ[key] = str(threads)
    sys.path.insert(0, str(Path('src').resolve()))
    ebm_deps = Path('artifacts/acceleration/deps-ebm')
    if ebm_deps.is_dir():
        sys.path.insert(0, str(ebm_deps.resolve()))

    import pandas as pd
    from threadpoolctl import threadpool_limits

    from competitive import load
    from tadq.data import DATE, Y, require, sha
    from tadq.evaluation import splits
    from tadq.research.accel_micro import eligible_oot, evaluate, fit_meta, fit_scores, make_block

    v7_path, frozen_path = Path('configs/v7.json'), Path('configs/frozen.json')
    v7, frozen = read_json(v7_path), read_json(frozen_path)
    ref_path = Path('experiments/v7-summary-v2/fold_metrics.csv')
    data = Path('datos')
    sources = [CONFIG, v7_path, frozen_path, ref_path, data/'entrenamiento.csv', data/'diccionario.xlsx',
               Path(__file__), *map(Path, ['scripts/competitive.py', 'src/tadq/data.py',
                   'src/tadq/evaluation.py', 'src/tadq/models.py', 'src/tadq/research/accel_micro.py',
                   'src/tadq/research/v7.py', 'src/tadq/research/regime.py', 'src/tadq/research/competitive.py'])]
    versions = {name: version(name) for name in ('numpy', 'pandas', 'scipy', 'scikit-learn', 'joblib',
                                                'threadpoolctl', 'interpret-core', 'catboost', 'lightgbm')}
    require(versions['interpret-core'] == cfg['ebm_version'], 'Versión de interpret-core no congelada')
    manifest = dict(sources={p.as_posix(): sha(p) for p in sources}, versions=versions,
                    python=platform.python_version(), config=cfg)
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    if args.resume:
        require(manifest == read_json(out/'manifest.json'), 'Cambió el fingerprint')
    else:
        require(not (out/'manifest.json').exists(), 'Usa --resume o una nueva ruta de salida')
        write_json(out/'manifest.json', manifest)

    frame, fields = load(data)
    frame = frame[[*fields, DATE, Y]]
    months = sorted(frame[DATE].dt.strftime('%Y-%m').unique())
    require(months == ['2025-05', '2025-06', '2025-07', '2025-08'], 'Solo mayo–agosto permitido')
    ref = pd.read_csv(ref_path).query("method == 'v7_full'").set_index(['protocol', 'month'])
    plan = {(p, m): (tr, te) for p in cfg['folds'] for m, tr, te in splits(frame[DATE], p)}
    require(list(plan) == [(p, m) for p, mm in cfg['folds'].items() for m in mm], 'Cinco cortes no coinciden')
    k = frozen['competition']['lots']
    cache, results = {}, []

    def fit_block(key):
        tr, te = plan[key]
        train, validation = frame.loc[tr], frame.loc[te]
        scores, rate, guard, mt_fallback, seconds = fit_scores(train, validation.drop(columns=Y),
                                                               fields, cfg, v7, frozen)
        return make_block(key[1], scores, validation, guard, frozen), rate, mt_fallback, seconds

    def export():
        metrics_columns = ['protocol', 'month', 'method', 'family', 'mae', 'rate', 'actual_rate', 'oracle_mae']
        all_metrics = [row | dict(protocol=d['protocol'], month=d['month'])
                       for d in results for row in d['metrics']]
        all_runtime = [dict(protocol=d['protocol'], month=d['month'], stage=s, seconds=t, threads=threads)
                       for d in results for s, t in d['seconds'].items()]
        audit = [{k: d[k] for k in ('protocol', 'month', 'train_months', 'oot_candidates', 'meta', 'multitask', 'guard')}
                 for d in results]
        atomic_write(out/'fold_metrics.csv', pd.DataFrame(all_metrics, columns=metrics_columns).to_csv(index=False))
        atomic_write(out/'runtime.csv', pd.DataFrame(all_runtime).to_csv(index=False))
        write_json(out/'oot_eligibility.json', audit)

    with threadpool_limits(limits=threads):
        for (protocol, month), (tr, _) in plan.items():
            path = out/f'{protocol}-{month}.json'
            if path.exists():
                results.append(read_json(path))
                continue
            begin = perf_counter()
            key = protocol, month
            block, rate, mt_fallback, seconds = fit_block(key)
            cache[key] = block
            train_months = sorted(frame.loc[tr, DATE].dt.strftime('%Y-%m').unique())
            candidates = eligible_oot(month, train_months, protocol, months)
            oot, regenerated = [], 0
            start = perf_counter()
            for candidate in candidates:
                if not candidate['eligible']:
                    continue
                inner = protocol, candidate['oot_month']
                itr, _ = plan[inner]
                actual = sorted(frame.loc[itr, DATE].dt.strftime('%Y-%m').unique())
                require(not (itr & ~tr).any() and actual == candidate['inner_train_months'], 'Historia interna no coincide')
                if inner not in cache:
                    cache[inner] = fit_block(inner)[0]
                    regenerated += 1
                oot.append(cache[inner])
            seconds['oot_rebuild'] = perf_counter()-start
            start = perf_counter()
            scores, meta = fit_meta(block['scores'], oot, cfg)
            seconds['meta'] = perf_counter()-start
            start = perf_counter()
            metrics = evaluate(block['scores'] | scores, block['y'], rate, block['guard'], block['parts'], k)
            expected = ref.loc[key]
            base = metrics[0]
            require(all(abs(base[m] - expected[m]) < 1e-8 for m in ('mae', 'rate', 'oracle_mae')),
                    'v7 no coincide con referencia')
            seconds['evaluation'] = perf_counter()-start
            seconds['fold_total'] = perf_counter()-begin
            result = dict(protocol=protocol, month=month, train_months=train_months, metrics=metrics, seconds=seconds,
                          oot_candidates=candidates, meta=meta, guard=block['guard'], oot_regenerated=regenerated,
                          multitask=dict(eligible=not mt_fallback, fallback='v7_full' if mt_fallback else None))
            write_json(path, result)
            results.append(result)
            export()
            print(protocol, month, 'seconds', round(seconds['fold_total'], 2), flush=True)
    export()


if __name__ == '__main__':
    main()
