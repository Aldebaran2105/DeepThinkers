"""B: five-fold archive-only macro hierarchy with a frozen EBM allocation replay."""
import argparse
import gc
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

for var in ('OMP_NUM_THREADS', 'OMP_THREAD_LIMIT', 'OPENBLAS_NUM_THREADS',
            'MKL_NUM_THREADS', 'BLIS_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[var] = '1'
sys.path.insert(0, str(Path('src').resolve()))
sys.path.append(str(Path('artifacts/acceleration/deps-ebm').resolve()))

import numpy as np
import pandas as pd
from joblib import parallel_config
from scipy.special import expit
from threadpoolctl import threadpool_limits

from tadq.data import CATS, DATE, ID, RESERVED, Y, require, sha
from tadq.evaluation import aggregate, partitions, reconcile, round_counts, splits
from tadq.research.v7 import fit_design, matrix

OUT = Path('experiments/ensfinal/b/run')
PORTFOLIO = Path('experiments/final_competitive_research/portfolio')
QUANT = Path('experiments/acceleration/quant')
DEPENDENCE = Path('experiments/ultimate_final/b')
PAIRED_REF = Path('experiments/ultimate_final/c/lot_scores.csv')
TRAIN, DICT = Path('datos/entrenamiento.csv'), Path('datos/diccionario.xlsx')
SCREEN = Path('configs/final_competitive_research/screen.json')
V7, FROZEN = Path('configs/v7.json'), Path('configs/frozen.json')
EBM = Path('configs/acceleration/micro.json')
PRIVATE = Path('configs/final_predictive_attack/research.json')
LIMA = timezone(timedelta(hours=-5))
STOP = datetime(2026, 12, 4, 17, 10, tzinfo=LIMA)
HISTORY = ('2025-05', '2025-06', '2025-07', '2025-08')
COUNT = ('B04_friedman', 'B05_median_sweep', 'B06_tsmax')
DENSITY = ('B01_kdey_ml', 'B02_kdey_hd', 'B03_kdey_cs', 'B08_gmm_ml', 'B09_ot_w1')
LIKELIHOOD = ('independent_source_median', 'copula_source_median')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def peak_mib():
    if os.name != 'nt':
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (2**20 if sys.platform == 'darwin' else 1024)
    import ctypes as c
    from ctypes import wintypes as w

    class Counters(c.Structure):
        _fields_ = [('cb', w.DWORD), ('faults', w.DWORD)] + [
            ('peak', c.c_size_t), *[(f'counter{i}', c.c_size_t) for i in range(7)]]

    counters = Counters(c.sizeof(Counters))
    proc = c.windll.kernel32.GetCurrentProcess
    proc.restype = w.HANDLE
    read = c.windll.psapi.GetProcessMemoryInfo
    read.argtypes = (w.HANDLE, c.POINTER(Counters), w.DWORD)
    require(read(proc(), c.byref(counters), counters.cb), 'Failed to read peak working set')
    return counters.peak / 2**20


def month_keys(dates):
    return dates.astype('string').str.slice(0, 7)


def load_months(months, fields, features=True):
    # Chunked parser; still preserve exact original row order and pandas numeric parser.
    keep_columns = [DATE, Y, *fields] if features else [DATE, Y]
    types = {DATE: 'string', Y: 'int8', **{c: 'string' for c in CATS if features}}
    chunks = []
    kwargs = dict(usecols=keep_columns, dtype=types, keep_default_na=False, na_values=['', 'NA'])
    for frame in pd.read_csv(TRAIN, chunksize=24_000, **kwargs):
        keep = month_keys(frame[DATE]).isin(months)
        if keep.any():
            chunks.append(frame.loc[keep])
    out = pd.concat(chunks, ignore_index=True)
    del chunks, frame
    require(out[Y].isin((0, 1)).all(), 'Invalid history labels')
    out[DATE] = pd.to_datetime(out[DATE], format='%Y-%m-%d')
    require(out[DATE].dt.is_month_end.all(), 'Invalid history dates')
    return out


def hist_matrix(design, frame, first=20_000):
    """Materialize the exact requested matrix in batches to limit peak RAM."""
    values = None
    for i in range(0, len(frame), first):
        block = np.column_stack(matrix(design, frame.iloc[i:i+first]))
        if values is None:
            values = np.empty((len(frame), block.shape[1]), dtype=block.dtype)
        values[i:i+len(block)] = block
    return values


def replay_fit(hist, fields, v7, ebm, seed):
    from interpret.glassbox import ExplainableBoostingClassifier

    train = load_months(hist, fields)
    design = fit_design(train, fields, v7)
    x, y = hist_matrix(design, train), train[Y].to_numpy(copy=True)
    del train
    gc.collect()
    model = ExplainableBoostingClassifier(**ebm['ebm'], random_state=seed, n_jobs=1)
    with parallel_config(backend='threading'):
        require(datetime.now(LIMA) < STOP, 'No start at/after 17:10 Lima')
        model.fit(x, y)
    return design, model


def fold_table(path, observed=False):
    data = pd.read_csv(path)
    if observed:
        data = data[data.scenario.eq('observed')]
    return data.set_index(['protocol', 'month', 'method'], verify_integrity=True)


def macro_bank(src, diag, screen, quant, dependence, champion):
    hist = float(np.median(src))
    anchor, weight = diag['anchor'], diag['quality']
    members = {'source_median': hist, 'transport_anchor': anchor, 'rff_joint_source_median':
               float(np.median(diag['rates']))} | quant | dependence
    require(all(np.isfinite(x) and 0 <= x <= 1 for x in members.values()), 'Invalid macro member')
    median = np.median
    subfamilies = dict(prior_transport=median([hist, anchor]),
                       score_adjusted=median([quant[k] for k in COUNT]),
                       score_density=median([quant[k] for k in DENSITY]),
                       feature_likelihood=median(list(dependence.values())),
                       feature_rff=members['rff_joint_source_median'])
    families = dict(prior_transport=subfamilies['prior_transport'],
                    score_quantification=median([subfamilies['score_adjusted'], subfamilies['score_density']]),
                    feature_mixtures=median([subfamilies['feature_rff'], subfamilies['feature_likelihood']]))
    flat, hierarchical = median(list(members.values())), median(list(families.values()))

    def guard(rate):
        return anchor + weight * float(np.clip(screen['weight'] * (rate-anchor), -screen['cap'], screen['cap']))

    require(abs(guard(members['rff_joint_source_median'])-champion) < 1e-10, 'Archived RFF cap mismatch')
    return dict(ebm_cap=champion, source_median=hist, ebm_anchor=anchor,
                flat_median_cap=guard(flat), family_hierarchical_cap=guard(hierarchical)), dict(
                    members=members, subfamilies=subfamilies, families=families, raw_flat=flat,
                    raw_hierarchical=hierarchical, flat_saturated=abs(guard(flat)-anchor) >= screen['cap']-1e-12,
                    hierarchy_saturated=abs(guard(hierarchical)-anchor) >= screen['cap']-1e-12)


def score(y, bank, k, seeds, panel):
    for seed, lots, order in partitions(len(y), k, seeds):
        actual = aggregate(y, lots, k)
        sizes = np.bincount(lots, minlength=k)
        for name, p in bank.items():
            predicted = aggregate(p, lots, k)
            counts = round_counts(predicted, sizes)
            require(counts.sum() == round(p.sum()) and ((0 <= counts) & (counts <= sizes)).all(),
                    'Invalid integer decision')
            err = abs(counts-actual)
            yield dict(panel=panel, seed=seed, method=name, mae14=err[order[:14]].mean(),
                       mae6=err[order[14:]].mean(), mae20=err.mean(),
                       float_mae20=abs(predicted-actual).mean(), predicted_total=int(counts.sum()),
                       actual_total=int(actual.sum()))


def run(out):
    started = perf_counter()
    screen, v7, frozen, ebm, private = map(read_json, (SCREEN, V7, FROZEN, EBM, PRIVATE))
    require(version('interpret-core') == ebm['ebm_version'], 'Unexpected EBM version')
    require(private['partitions'] == 128 and frozen['competition']['lots'] == 20, 'Paired panel changed')
    fields = tuple(c for c in pd.read_excel(DICT, sheet_name='Diccionario', skiprows=5)['Variable']
                   if c not in RESERVED)
    require(set(pd.read_csv(TRAIN, nrows=0)) == set(fields) | {DATE, Y, ID}, 'Unexpected history schema')
    history = pd.read_csv(TRAIN, usecols=[DATE, Y], dtype={Y: 'int8'}, parse_dates=[DATE])
    periods = month_keys(history[DATE])
    require(tuple(sorted(periods.unique())) == HISTORY, 'Unexpected input months')
    folds = {(proto, month): tuple(sorted(periods[tr].unique()))
             for proto in ('rolling', 'embargo') for month, tr, _ in splits(history[DATE], proto)}
    require(set(folds) == {(p, m) for p, ms in ebm['folds'].items() for m in ms} and len(folds) == 5,
            'Unexpected fold grid')
    hist_rates = history[Y].groupby(periods).mean().to_dict()
    paths = [Path(__file__), TRAIN, DICT, SCREEN, V7, FROZEN, EBM, PRIVATE, PAIRED_REF,
             OUT.parent/'design.md', Path('src/tadq/research/v7.py'), Path('src/tadq/evaluation.py')]
    for archive in (PORTFOLIO, QUANT, DEPENDENCE):
        manifest = read_json(archive/'manifest.json')
        recorded = manifest.get('hashes', manifest.get('fingerprints'))
        for p in (TRAIN, DICT, FROZEN):
            require(sha(p) == recorded[p.as_posix()], f'{archive} history/config fingerprint mismatch')
        paths.extend([archive/'manifest.json', archive/'fold_metrics.csv'])
    paths.extend(PORTFOLIO/f'{p}-{m}.json' for p, m in folds)
    ref = fold_table(PORTFOLIO/'fold_metrics.csv')
    quant = fold_table(QUANT/'fold_metrics.csv')
    dep = fold_table(DEPENDENCE/'fold_metrics.csv', True)
    require(all(set(table.index.droplevel('method')) == set(folds) for table in (ref, quant, dep)),
            'Archives do not cover exactly the same five folds')
    old = pd.read_csv(PAIRED_REF).query("mode == 'operational' and method == 'ebm_cap'")
    old = old.set_index(['protocol', 'month', 'panel', 'seed'], verify_integrity=True)
    rate_by_fold = {}
    provenance = []
    for key, hist in folds.items():
        proto, month = key
        diag = read_json(PORTFOLIO/f'{proto}-{month}.json')['diagnostic']
        require(diag['quality'] == 1 and len(diag['rates']) == len(hist), 'Archive guard/hist mismatch')
        q = {name: quant.at[(*key, name), 'rate'] for name in (*COUNT, *DENSITY)}
        d = {name: dep.at[(*key, name), 'rate'] for name in LIKELIHOOD}
        rate_by_fold[key], detail = macro_bank([hist_rates[m] for m in hist], diag, screen, q, d,
                                              ref.at[(*key, 'ebm_cap'), 'rate'])
        provenance.append(dict(protocol=proto, month=month, train_months=hist, **detail))
    out.mkdir(parents=True, exist_ok=False)
    (out/'manifest.json').write_text(json.dumps(dict(threads=1, stop_lima=STOP.isoformat(),
        allocation='Exact frozen EBM refit only, once per unique historical training window',
        loss_weighting='None; only June rolling is an eligible non-July same-protocol pseudo-target',
        versions={k: version(k) for k in ('numpy', 'pandas', 'scipy', 'interpret-core', 'scikit-learn')},
        sha256={p.as_posix(): sha(p) for p in paths}), indent=2), encoding='utf-8')
    (out/'macro_provenance.json').write_text(json.dumps(provenance, indent=2), encoding='utf-8')

    rows, runtime, rate_rows = [], [], []
    for hist in dict.fromkeys(folds.values()):
        clock = perf_counter()
        design, model = replay_fit(hist, fields, v7, ebm, frozen['seed'])
        fit_secs = perf_counter()-clock
        for key, sources in folds.items():
            if sources != hist:
                continue
            proto, month = key
            target = load_months((month,), fields)
            raw = expit(model.decision_function(hist_matrix(design, target.drop(columns=Y))))
            rates = rate_by_fold[key]
            bank = {name: reconcile(raw, rate, 1) for name, rate in rates.items()}
            y = target[Y].to_numpy(copy=True)
            del target
            np.testing.assert_allclose(y.mean(), ref.at[(*key, 'ebm_cap'), 'actual_rate'], atol=1e-12, rtol=0)
            base = dict(protocol=proto, month=month)
            k = frozen['competition']['lots']
            panels = [('frozen', frozen['partition_seeds']), ('historical14',
                       range(private['seed_start'], private['seed_start']+private['partitions']))]
            for panel, seeds in panels:
                results = list(score(y, bank, k, seeds, panel))
                champ = pd.DataFrame(r for r in results if r['method'] == 'ebm_cap').set_index('seed')
                archived = old.loc[key+(panel,)].loc[champ.index]
                cols = ['mae14', 'mae6', 'mae20', 'predicted_total', 'actual_total']
                np.testing.assert_allclose(champ[cols], archived[cols], atol=1e-10, rtol=0)
                if panel == 'frozen':
                    np.testing.assert_allclose(champ.float_mae20.mean(), ref.at[(*key, 'ebm_cap'), 'mae'],
                                               atol=1e-7, rtol=0)
                rows.extend(base | r for r in results)
            rate_rows.extend(base | dict(method=name, rate=rate, actual_rate=y.mean(), n=len(y),
                                         signed_pp=100*(rate-y.mean())) for name, rate in rates.items())
            print(proto, month, 'verified archive', f'{perf_counter()-clock:.1f}s',
                  f'peak {peak_mib():.0f} MiB', flush=True)
        del model, design
        gc.collect()
        runtime.append(dict(history=';'.join(hist), fit_seconds=fit_secs, bundle_seconds=perf_counter()-clock,
                            peak_mib=peak_mib()))

    scores = pd.DataFrame(rows).sort_values(['protocol', 'month', 'panel', 'seed', 'method'])
    keys = ['protocol', 'month', 'panel', 'seed']
    cols = ['mae14', 'mae20', 'mae6']
    rates = pd.DataFrame(rate_rows)
    fold = scores.groupby(keys[:-1]+['method'], sort=False)[cols].mean().reset_index().merge(
        rates, on=['protocol', 'month', 'method'], validate='many_to_one')
    panel = scores[scores.panel.eq('historical14')]
    base_rows = panel[panel.method.eq('ebm_cap')].set_index(keys)[cols]
    source_rows = panel[panel.method.eq('source_median')].set_index(keys)[cols]
    pair = panel.set_index(keys+['method'])[cols].join(base_rows.add_prefix('champion_')).join(
        source_rows.add_prefix('source_')).reset_index()
    require(len(pair) == 5*128*len(rate_rows)//5 and not pair.isna().any().any(), 'Pairing failed')
    for m in cols:
        pair[f'delta_{m}_champion'] = pair[m]-pair[f'champion_{m}']
        pair[f'delta_{m}_source'] = pair[m]-pair[f'source_{m}']
    pair['win14_champion'] = pair.delta_mae14_champion < 0
    pair['tie14_champion'] = pair.delta_mae14_champion == 0
    pair['win14_source'] = pair.delta_mae14_source < 0
    pair['tie14_source'] = pair.delta_mae14_source == 0
    paired_fold = pair.groupby(['protocol', 'month', 'method'])[
        [c for c in pair.columns if c.startswith(('delta_', 'win14_', 'tie14_'))]].mean().reset_index()
    selected = fold[fold.panel.eq('historical14')].merge(paired_fold, on=['protocol', 'month', 'method'])
    groups = {'all': selected, 'rolling': selected[selected.protocol.eq('rolling')],
              'embargo': selected[selected.protocol.eq('embargo')],
              'non_july': selected[selected.month.ne('2025-07')], 'july': selected[selected.month.eq('2025-07')]}
    report = pd.concat([group.groupby('method')[cols+['delta_mae14_champion', 'delta_mae14_source',
                                                     'win14_champion', 'win14_source']].mean().assign(regime=name)
                        for name, group in groups.items()]).reset_index()
    for name, table in [('fold_metrics', fold), ('lot_scores', scores), ('paired_deltas', pair),
                        ('paired_summary', paired_fold), ('regimes', report), ('runtime', pd.DataFrame(runtime))]:
        table.to_csv(out/f'{name}.csv', index=False)
    print(f'Done: {perf_counter()-started:.1f}s, {len(pair)} paired rows, peak {peak_mib():.0f} MiB', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=OUT)
    with threadpool_limits(limits=1):
        run(parser.parse_args().out)
