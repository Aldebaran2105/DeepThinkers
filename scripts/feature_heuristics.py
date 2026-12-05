"""Source-only feature representations for the frozen profile-logistic LightGBM."""
import argparse
import json
import time
from pathlib import Path

from nonlinear_fe import (CATS, DATA, DATE, PARAMS, RESERVED, ROUNDS, Y, expit, lgb,
                          load, np, pd, profile, reconcile, score, sha, splits, threadpool_limits)

ROOT = Path('experiments/feature_heuristics')
OOT = Path('experiments/heuristic_attack/oot')
ARCH = Path('experiments/last_optimization/run/paired.csv')
SEEDS = range(81927, 82055)
CARD = 'MTOUSO_TARJETA_RCC'
EXPOSURE = 'SALCAP_TOT_RCC'
INCOME = 'INGRESO'
VARS = (EXPOSURE, 'SALDO_VIGENTE', INCOME, CARD, 'NRO_DESEMBOLSOS_ENT_ULT60M', 'AVANCE_CUO_TOT')
MIN_PROFILE = 500


def finite(x, c):
    return x[c].to_numpy(dtype=float)


def card_profile(x):
    a = finite(x, CARD)
    return np.where(a > 0, 1, np.where(a == 0, 0, -1))


def fit_reference(x, period):
    """One bank per eligible source; no target labels or destination statistics."""
    profiles = card_profile(x)
    refs = []
    for month in sorted(set(period)):
        mask = period == month
        ref = {}
        for c in VARS:
            a = finite(x, c)
            for key, group in [('all', mask), ('positive', mask & (a > 0)),
                               (0, mask & (profiles == 0)), (1, mask & (profiles == 1))]:
                s = np.sort(a[group & np.isfinite(a)])
                if len(s) >= MIN_PROFILE:
                    q1, med, q3 = np.percentile(s, [25, 50, 75])
                    ref[c, key] = (s, med, q3-q1)
        refs.append(ref)
    return refs


def relative(a, records, mode):
    out = np.full(len(a), np.nan)
    ok = np.isfinite(a)
    if mode == 'iqr':
        records = [r for r in records if r[2] > 0]
    if not records or not ok.any():
        return out
    v = a[ok]
    if mode == 'rank':
        est = [(np.searchsorted(s, v, 'left')+np.searchsorted(s, v, 'right'))/(2*len(s))
               for s, _, _ in records]
    elif mode == 'iqr':
        est = [np.clip((v-med)/iqr, -10, 10) for _, med, iqr in records]
    else:
        est = [np.sign(v-med)*np.log1p(abs(v-med)) for _, med, _ in records]
    out[ok] = np.median(est, axis=0)
    return out


def ratio(n, d, subset=False):
    good = np.isfinite(n) & np.isfinite(d) & (n >= 0) & (d > 0)
    if subset:
        good &= n <= d
    return np.divide(n, d, out=np.full(len(n), np.nan), where=good)


def augment(x, refs, arm):
    features = {}
    p = card_profile(x)
    f = lambda c: finite(x, c)
    for c in VARS if arm in ('b', 'c', 'e') else ():
        a = f(c)
        bank = lambda k: [ref[c, k] for ref in refs if (c, k) in ref]
        if arm in ('b', 'e'):
            features[c+'__pct'] = relative(a, bank('all'), 'rank')
            if c in (CARD, EXPOSURE, INCOME, 'NRO_DESEMBOLSOS_ENT_ULT60M'):
                features[c+'__positive_pct'] = relative(np.where(a > 0, a, np.nan), bank('positive'), 'rank')
                features[c+'__zero'] = (a == 0)
                features[c+'__missing'] = ~np.isfinite(a)
            if c in ('SALDO_VIGENTE', EXPOSURE, INCOME):
                z = features[c+'__pct'].copy()
                for group in (0, 1):
                    if bank(group):
                        z[p == group] = relative(a[p == group], bank(group), 'rank')
                features[c+'__profile_pct'] = z
        if arm in ('c', 'e'):
            features[c+'__median_dist'] = relative(a, bank('all'), 'median')
            z = relative(a, bank('all'), 'iqr')
            for group in (0, 1):
                if any(s[2] > 0 for s in bank(group)):
                    z[p == group] = relative(a[p == group], bank(group), 'iqr')
            features[c+'__profile_iqr'] = z
    if arm in ('d', 'e'):
        features.update(
            rcc_balance_in_income_months=ratio(f(EXPOSURE), f(INCOME)),
            card_balance_in_income_months=ratio(f(CARD), f(INCOME)),
            card_entity_breadth=ratio(f('NROENT_USO_TARJ_RCC'), f('NROENT_TOT_RCC'), subset=True),
            rcc_balance_per_entity=ratio(f(EXPOSURE), f('NROENT_TOT_RCC')),
            disbursements_per_active_month_60m=ratio(f('NRO_DESEMBOLSOS_ENT_ULT60M'), f('NRO_MESES_ACTIVO_ENT_ULT60M')),
        )
    if arm == 'e':
        for c in (CARD, EXPOSURE):
            features[c+'__rank_minus_income'] = features[c+'__pct'] - features[INCOME+'__pct']
    extra = pd.DataFrame(features, index=x.index, dtype='float32')
    assert not set(x) & set(extra) and not set(x) & RESERVED
    return pd.concat([x, extra], axis=1)


def fit_fe(train, y, period):
    cells = [(i, y[i].mean()) for m in sorted(set(period)) if len(i := np.flatnonzero(period == m))]

    def objective(z, _):
        p, grad = profile(z, y, cells)
        return grad, np.maximum(p*(1-p), 1e-8)

    ds = lgb.Dataset(train, label=y, categorical_feature=list(CATS), params=PARAMS)
    return lgb.train(PARAMS | {'objective': objective}, ds, num_boost_round=ROUNDS)


def categories(train):
    return {c: pd.Index(train[c].dropna().unique()).sort_values() for c in CATS}


def prepare(x, levels, refs, arm):
    x = augment(x, refs, arm)
    for c, cat in levels.items():
        x[c] = pd.Categorical(x[c], categories=cat)
    return x


def run(arm, out):
    out.mkdir(parents=True)
    manifest = json.loads((OOT/'manifest.json').read_text())
    assert all(sha(Path(p)) == h for p, h in manifest['inputs'].items())
    f, fields = load(DATA)
    dates = f[DATE]; months = dates.dt.strftime('%Y-%m')
    assert set(months) == {'2025-05', '2025-06', '2025-07', '2025-08'}
    grid = [(p, m, tr, te) for p in ('rolling','embargo') for m,tr,te in splits(dates,p)]
    assert len(grid) == 5
    rows, metrics = [], []
    for hist in dict.fromkeys(tuple(sorted(set(months[tr]))) for _,_,tr,_ in grid):
        jobs = [j for j in grid if tuple(sorted(set(months[j[2]]))) == hist]
        tr = jobs[0][2]
        assert all(np.array_equal(tr, j[2]) for j in jobs)
        start = time.monotonic()
        x = f.loc[tr, list(fields)]; y = f.loc[tr,Y].to_numpy(float); period = months[tr].to_numpy()
        levels = categories(x); refs = fit_reference(x, period)
        tx = prepare(x, levels, refs, arm)
        model = fit_fe(tx, y, period)
        for protocol, month, _, te in jobs:
            file = f'{protocol}-{month}.npz'
            assert sha(OOT/file) == next(r['sha256'] for r in manifest['folds'] if r['file'] == file)
            with np.load(OOT/file, allow_pickle=False) as a:
                p, base, fe, truth, idx = [a[k] for k in ('ebm', 'blend', 'fe', 'y', 'row')]
                rate = float(a['rate'])
            np.testing.assert_array_equal(idx, f.loc[te].index)
            np.testing.assert_array_equal(truth, f.loc[te,Y])
            dest = prepare(f.loc[te,list(fields)], levels, refs, arm)
            q = reconcile(expit(model.predict(dest, raw_score=True)), rate, 1)
            assert np.isfinite(q).all() and abs(q.mean()-rate) < 1e-12
            rr, pp = score(truth, {'blend50':base, 'lgb_fixed_effects':fe, 'ebm_cap':p,
                                  arm:q, arm+'50':.5*(p+q)}, 20, SEEDS)
            rows.extend(dict(protocol=protocol,month=month,**r) for r in rr)
            metrics.extend(dict(protocol=protocol,month=month,signed_pp=100*(rate-truth.mean()),**r) for r in pp)
        print(arm,hist,len(tx.columns),round(time.monotonic()-start,1),flush=True)
    r = pd.DataFrame(rows)
    keys = ['protocol','month','mode','seed','method']
    cols = ['mae14','mae20','predicted_total','actual_total']
    old = pd.read_csv(ARCH).set_index(keys)
    ref = r[r.method.isin(['blend50','lgb_fixed_effects','ebm_cap'])].set_index(keys)
    np.testing.assert_allclose(ref[cols],old.loc[ref.index,cols],rtol=0,atol=1e-11)
    reference = r[r.method.eq('blend50')].set_index(keys[:-1]); r = r.join(reference.mae14.rename('base14'),on=keys[:-1]); r['delta'] = r.mae14-r.base14
    for c in ('predicted_total','actual_total'):
        np.testing.assert_array_equal(r[c],reference.loc[r.set_index(keys[:-1]).index,c])
    r.to_csv(out/'paired.csv',index=False)
    pd.DataFrame(metrics).to_csv(out/'proper.csv',index=False)
    paths = [Path(__file__),Path('scripts/nonlinear_fe.py'),OOT/'manifest.json',ARCH,*out.glob('*.csv')]
    (out/'manifest.json').write_text(json.dumps(dict(arm=arm,rounds=ROUNDS,params=PARAMS,lightgbm=lgb.__version__,
        hashes={p.as_posix():sha(p) for p in paths}),indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('arm', choices='bcde')
    parser.add_argument('--out',type=Path)
    args = parser.parse_args()
    with threadpool_limits(limits=3):
        run(args.arm,args.out or ROOT/args.arm)
