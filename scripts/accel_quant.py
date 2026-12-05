"""Run B01–B09. Historical labels only; resumable aggregate checkpoints."""

import argparse
import json
import os
from pathlib import Path
import sys
from time import perf_counter


def write_json(path, obj):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    tmp.replace(path)


def main():
    started = perf_counter()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--out', type=Path, default=Path('experiments/acceleration/quant'))
    p.add_argument('--resume', action='store_true')
    args = p.parse_args()
    cfg_path = Path('configs/acceleration/quant.json')
    frozen_path = Path('configs/frozen.json')
    cfg, frozen = (json.loads(path.read_text(encoding='utf-8')) for path in (cfg_path, frozen_path))
    n = cfg['threads']
    if not isinstance(n, int) or not 1 <= n <= 3:
        p.error('threads must be between 1 and 3')
    for var in ('OMP_NUM_THREADS', 'OMP_THREAD_LIMIT', 'MKL_NUM_THREADS', 'OPENBLAS_NUM_THREADS',
                'NUMEXPR_NUM_THREADS', 'BLIS_NUM_THREADS', 'VECLIB_MAXIMUM_THREADS'):
        os.environ[var] = str(n)

    import numpy as np
    import pandas as pd
    import scipy
    import sklearn
    from threadpoolctl import threadpool_info, threadpool_limits

    from tadq.data import CATS, DATE, ID, RESERVED, read_frame, sha
    from tadq.evaluation import splits
    from tadq.research.accel_quant import evaluate

    training, dictionary = Path('datos/entrenamiento.csv'), Path('datos/diccionario.xlsx')
    src = Path('src/tadq')
    paths = [training, dictionary, cfg_path, frozen_path, Path('scripts/accel_quant.py'),
             *(src / fname for fname in ('delivery.py', 'models.py', 'data.py', 'evaluation.py',
                                         'research/accel_quant.py'))]
    hashes = {path.as_posix(): sha(path) for path in paths}
    manifest = dict(fingerprints=hashes, threads=n, budget_seconds=cfg['budget_wall_seconds'],
                    versions=dict(python=sys.version.split()[0], numpy=np.__version__, pandas=pd.__version__,
                                  scipy=scipy.__version__, sklearn=sklearn.__version__))
    anchors = json.loads(Path('experiments/v7-v1/fingerprints.json').read_text(encoding='utf-8'))
    anchors = {k.replace('\\', '/'): v for k, v in anchors.items()}
    if any(anchors[x.as_posix()] != hashes[x.as_posix()] for x in (training, dictionary, frozen_path)):
        raise ValueError('Historical input/partitions differ from the frozen five-fold benchmark')

    def save_csv(name, rows, columns=None):
        dest = args.out / name
        tmp = dest.with_suffix('.tmp')
        pd.DataFrame(rows, columns=columns).to_csv(tmp, index=False)
        tmp.replace(dest)

    with threadpool_limits(limits=n):
        pools = threadpool_info()
        if any(pool['num_threads'] > n for pool in pools):
            raise RuntimeError('Native thread budget exceeded')
        manifest['threadpools'] = [dict(api=x['internal_api'], threads=x['num_threads']) for x in pools]
        args.out.mkdir(parents=True, exist_ok=True)
        checkpoints = args.out / 'checkpoints'
        manifest_path = args.out / 'manifest.json'
        if args.resume:
            if json.loads(manifest_path.read_text(encoding='utf-8')) != manifest:
                raise ValueError('Changed code, data, libraries or thread settings')
        else:
            checkpoints.mkdir(exist_ok=False)
            write_json(manifest_path, manifest)

        load_start = perf_counter()
        names = pd.read_excel(dictionary, sheet_name='Diccionario', skiprows=5)['Variable']
        fields = tuple(name for name in names if name not in RESERVED)
        frame = read_frame(training, fields, CATS, True).drop(columns=[ID])
        if set(frame[DATE].dt.strftime('%Y-%m')) != {'2025-05', '2025-06', '2025-07', '2025-08'}:
            raise ValueError('Unexpected historical months')
        checkpoints_by_fold = {(proto, month): (tr, te) for proto in ('rolling', 'embargo')
                               for month, tr, te in splits(frame[DATE], proto)}
        if [tuple(x) for x in cfg['folds']] != list(checkpoints_by_fold):
            raise ValueError('Frozen five-fold contract changed')
        durations = [dict(protocol='all', month='', stage='input', inner_fold=0,
                          seconds=perf_counter()-load_start, threads=n)]
        metrics, diagnostics = [], []
        for (proto, month), (tr, te) in checkpoints_by_fold.items():
            dest = checkpoints / f'{proto}-{month}.json'
            if dest.exists():
                result = json.loads(dest.read_text(encoding='utf-8'))
            else:
                if perf_counter()-started >= cfg['budget_wall_seconds']:
                    raise SystemExit('Budget exhausted before next checkpoint; use --resume')
                result = evaluate(frame.loc[tr], frame.loc[te], fields, cfg, frozen)
                write_json(dest, result)
            key = dict(protocol=proto, month=month)
            metrics.extend(dict(**key, **row) for row in result['rows'])
            diagnostics.extend(dict(**key, **row) for row in result['diagnostics'])
            durations.extend(dict(**key, **row, threads=n) for row in result['timings'])
            flagged = sum(row['fallback'] != 'none' for row in result['diagnostics'])
            print(f'{proto} {month}: {len(result["rows"])} métodos, {flagged} fallbacks, '
                  f'{result["timings"][-1]["seconds"]:.2f}s', flush=True)
        save_csv('fold_metrics.csv', metrics,
                 ['protocol', 'month', 'method', 'family', 'mae', 'rate', 'actual_rate', 'oracle_mae'])
        save_csv('fallback.csv', diagnostics)
        durations.append(dict(protocol='all', month='', stage='run_wall', inner_fold=0,
                              seconds=perf_counter()-started, threads=n))
        save_csv('runtime.csv', durations)


if __name__ == '__main__':
    main()
