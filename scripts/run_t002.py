"""T002: exploratory historical experiments only; no test inference."""
import argparse
import json
from pathlib import Path
import platform
import subprocess
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.special import expit
from scipy.stats import ks_2samp, spearmanr

from tadq.benchmark import save
from tadq.data import CATS, DATE, RESERVED, Y, read_frame, sha
from tadq.evaluation import historical, metrics, partitions, reconcile, splits
from tadq.models import fit_model, inputs, predict, prepare
from tadq.research.regime import calibration, change, common_factor_comparison, fit_shared, logits, quantifiers


def scorer(fit, fields, cfg):
    config = dict(logistic={'C': cfg['C'], 'max_iter': cfg['max_iter']}, seed=cfg['seed'])
    return fit_model('logistic', inputs(fit, fields), fit[Y], CATS, config)


def score(model, vocab, df, fields):
    return predict(model, vocab, 'logistic', inputs(df, fields), CATS)


def cuts(series, bins):
    return np.r_[-np.inf, np.unique(series.quantile(np.arange(1, bins) / bins)), np.inf]


def segment_diagnostics(months, fields, cfg):
    # Same May scorer and same bins across June, July, August; May is excluded from the comparisons.
    fit = months[0]
    model, vocab = scorer(fit, fields, cfg)
    boundaries = cuts(pd.Series(score(model, vocab, fit, fields)), 10)
    keys = {'cash_balance': 'SALDO_VIGENTE', 'concentration': 'SOW_ENT',
            'amortization': 'AVANCE_MONTO_MAX'}
    financial_edges = {k: cuts(fit[c], 4) for k, c in keys.items()}
    tables, calibrations = {}, []
    for df in months[1:]:
        m = df[DATE].iloc[0].strftime('%Y-%m')
        p = score(model, vocab, df, fields)
        a, b = calibration(p, df[Y].to_numpy())
        calibrations.append(dict(month=m, intercept=a, slope=b))
        groups = {'score_decile': pd.cut(p, boundaries, labels=False),
                  'card_usage': df.NROENT_USO_TARJ_RCC.gt(0).astype(float).where(df.NROENT_USO_TARJ_RCC.notna())}
        groups.update({k: pd.cut(df[c], financial_edges[k], labels=False) for k, c in keys.items()})
        tables[m] = {k: df.groupby(np.asarray(g), dropna=True)[Y].agg(['size', 'mean']) for k, g in groups.items()}
    names = list(tables)
    matrix, common = [], []
    for t0, t1 in zip(names, names[1:]):
        for k in tables[t0]:
            joined = tables[t0][k].join(tables[t1][k], lsuffix='_ref', rsuffix='_target', how='inner')
            p, q = joined.mean_ref.to_numpy(), joined.mean_target.to_numpy()
            result = common_factor_comparison(p, q, joined.size_target)
            for form, val in result.items():
                common.append(dict(reference=t0, target=t1, segmentation=k, form=form,
                                   **{a: b for a, b in val.items() if a != 'loso_predictions'}))
            for i, (group, row) in enumerate(joined.iterrows()):
                matrix.append(dict(reference=t0, target=t1, segmentation=k, group=int(group) + int(k == 'score_decile'),
                                   rate_reference=p[i], rate_target=q[i], n_reference=int(row.size_ref),
                                   n_target=int(row.size_target), delta=float(q[i] - p[i]),
                                   rr=float(np.exp(change(p[i], q[i], 'multiplicative'))),
                                   odds_ratio=float(np.exp(change(p[i], q[i], 'logistic'))),
                                   **{f'loso_{f}': z['loso_predictions'][i] for f, z in result.items()}))
    return matrix, common, calibrations


def compare_propensity(fit, val, fields, cfg):
    model, vocab = scorer(fit, fields, cfg)
    transformer = model[0]
    x = transformer.transform(prepare(inputs(fit, fields), CATS, 'logistic', vocab))
    v = transformer.transform(prepare(inputs(val, fields), CATS, 'logistic', vocab))
    codes, months = pd.factorize(fit[DATE], sort=True)
    beta, offsets = fit_shared(x, fit[Y].to_numpy(), codes, cfg['C'], cfg['max_iter'])
    # Same optimizer/tolerance in both arms: a one-month fit must be identical.
    vanilla, single = fit_shared(x, fit[Y].to_numpy(), np.zeros(len(fit), dtype=int),
                                 cfg['C'], cfg['max_iter'])
    ref_x, val_x = x @ beta, v @ beta
    robust_offset = float(np.median(offsets))
    # Median over monthly residuals from a common, training-only reference offset.
    anchor = historical(fit, .5)
    expected = expit(ref_x + robust_offset)
    e_t = (fit.assign(residual=fit[Y].to_numpy()-expected).groupby(DATE).residual.mean())
    p = expit(v @ vanilla + single[0])
    shared = expit(val_x + robust_offset)
    norms = np.linalg.norm(beta) * np.linalg.norm(vanilla)
    return p, shared, dict(
        same_design_cosine=float(np.dot(beta, vanilla)/norms) if norms else None,
        relative_l2=float(np.linalg.norm(beta - vanilla) / np.linalg.norm(vanilla)),
        model_calibration=dict(zip(('intercept', 'slope'), calibration(p, val[Y]))),
        shared_calibration=dict(zip(('intercept', 'slope'), calibration(shared, val[Y]))),
        offsets={str(m.date()): float(v) for m,v in zip(months, offsets)},
        coefficients={n: [float(a), float(b)] for n,a,b in zip(transformer.get_feature_names_out(), vanilla, beta)},
        proposed_rates=dict(median=float(anchor['median']), last=float(anchor['last']),
                            half_last_median=float((anchor['median'] + anchor['last'])/2),
                            robust_offset=float(shared.mean()),
                            composition_corrected=float(np.clip(shared.mean() + np.median(e_t), 0, 1)),
                            normal=float(anchor['median']), elevated=float(fit.groupby(DATE)[Y].mean().max())))


def edges_for(ref, b):
    return np.r_[0., np.unique(np.quantile(ref, np.arange(1,b)/b)), 1.]


def real_quant(fit, val, fields, cfg, evaluate):
    first = fit[DATE].min()
    base, ref = fit[fit[DATE] == first], fit[fit[DATE] > first]
    if ref.empty:
        return {'status': 'unavailable_no_out_of_time_reference'}
    m, voc = scorer(base, fields, cfg)
    rp, vp = score(m, voc, ref, fields), score(m, voc, val, fields)
    ref_y, val_y, domains = ref[Y].to_numpy(), val[Y].to_numpy(), ref[DATE].to_numpy()
    res = dict(reference_months=[str(d.date()) for d in sorted(ref[DATE].unique())],
               scorer_month=str(first.date()), bins={},
               class_conditional_ks={str(y): float(ks_2samp(rp[ref_y==y], vp[val_y==y]).statistic) for y in [0,1]},
               reference_pcc=evaluate(vp))
    ia, ib = calibration(rp, ref_y)
    calibrated_rp, calibrated_vp = [expit(ia + ib*logits(s)) for s in [rp, vp]]
    for b in cfg['hist_bins']:
        q = quantifiers(rp, ref_y, vp, edges_for(rp, b), cfg['compatibility_tolerance'], domains)
        cal = quantifiers(calibrated_rp, ref_y, calibrated_vp, edges_for(calibrated_rp, b),
                          cfg['compatibility_tolerance'], domains)
        rates = {name: q[name] for name in ['pacc','em','hdy']}
        rates.update({f'lp_{t}': row['midpoint'] for t,row in q['lp'].items()})
        q['performance'] = {n: evaluate(reconcile(vp, r, 1)) for n,r in rates.items() if r is not None}
        q['em_platt'] = cal['em']
        q['em_platt_converged'] = cal['em_converged']
        q['performance']['em_platt'] = evaluate(reconcile(vp, cal['em'], 1))
        res['bins'][str(b)] = q
    return res


def synthetic(fit, ref, val, fields, cfg):
    m, voc = scorer(fit, fields, cfg)
    source_scores, vp = score(m, voc, ref, fields), score(m, voc, val, fields)
    ry = ref[Y].to_numpy()
    # EM requires a calibrated source score; fit Platt on an earlier reference,
    # then apply the exact same transformation to both score vectors.
    intercept, slope = calibration(source_scores, ry)
    rp, vp = expit(intercept + slope * logits(source_scores)), expit(intercept + slope * logits(vp))
    rng = np.random.default_rng(cfg['seed'])
    k = cfg['lots']
    parts = list(partitions(len(vp), k, cfg['partitions']))
    e = edges_for(rp, cfg['hist_bins'][0])
    observed = quantifiers(rp, ry, vp, e, cfg['compatibility_tolerance'], ref[DATE].to_numpy())
    uniform = rng.random(len(vp))
    fixed_x = []
    for shift in cfg['held_out_world_shift']:
        probs = expit(logits(vp) + shift)
        y = (uniform < probs).astype(int)
        guesses = {n: observed[n] for n in ['pacc','em','hdy']}
        guesses['lp'] = next(iter(observed['lp'].values()))['midpoint']
        fixed_x.append(dict(logit_shift=shift, expected=float(probs.mean()), realized=float(y.mean()),
                            errors={n: dict(rate=r, error=float(r-y.mean()),
                                            mae=metrics(y,reconcile(vp,r,1),parts,k)['mae'])
                                    for n,r in guesses.items() if r is not None}))
    # Controlled population: split the held-out reference independently; the target
    # is sampled from a disjoint pool conditional on class, changing only its prior.
    order = rng.permutation(len(rp))
    rr, pool = np.array_split(order, 2)
    n = len(vp)
    n1 = round(n * cfg['synthetic_prior'])
    sample = np.r_[rng.choice(pool[ry[pool]==0], n-n1), rng.choice(pool[ry[pool]==1], n1)]
    ia, ib = calibration(source_scores[rr], ry[rr])
    cal_ref, cal_target = (expit(ia + ib*logits(source_scores[i])) for i in [rr, sample])
    known_shift = quantifiers(cal_ref, ry[rr], cal_target, edges_for(cal_ref, cfg['hist_bins'][0]),
                              cfg['compatibility_tolerance'], ref[DATE].to_numpy()[rr])
    return dict(fixed_x=fixed_x, fixed_x_quantifiers=observed, pure_prior=known_shift, pure_prior_real=n1/n)


def lead_signals(months):
    fields = ['RATIOSALDO_RCC_3M', 'NROENT_DIR_CONSUMO_RCC_3M',
              'SALDO_CONSUMO_PROM_RCC_ULT3M', 'PROM_INC_RCC_ULT60M',
              'MTOUSO_TARJETA_RCC', 'SALDO_STDDEV_ENT_ULT6M', 'SALDO_STDDEV_ENT_ULT12M',
              'SALDO_STDDEV_ENT_ULT24M', 'SALDO_STDDEV_ENT_ULT60M']
    rows = []
    for c in fields:
        threshold = months[0][c].quantile(.75)
        for g in months:
            t = g[[c,Y]].dropna()
            flag = t[c].gt(threshold)
            rows.append(dict(variable=c, month=g[DATE].iloc[0].strftime('%Y-%m'),
                             train_may_p75=threshold, n=len(t),
                             share_above=flag.mean(), above_rate=t.loc[flag,Y].mean(),
                             rest_rate=t.loc[~flag,Y].mean(), spearman=spearmanr(t[c],t[Y]).statistic))
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--config', type=Path, default=Path('configs/t002.json'))
    args = ap.parse_args()
    if args.out.exists():
        ap.error('Seleccione un directorio nuevo')
    cfg = json.loads(args.config.read_text(encoding='utf-8'))
    started = perf_counter()
    source = Path('datos/entrenamiento.csv')
    book = Path('datos/diccionario.xlsx')
    dictionary = pd.read_excel(book, sheet_name='Diccionario', skiprows=5)
    fields = tuple(c for c in dictionary.Variable if c not in RESERVED)
    tr = read_frame(source, fields, CATS, True)
    months = [g for _,g in tr.groupby(DATE)]
    matrix, common, cal = segment_diagnostics(months, fields, cfg)
    results = {}
    for protocol in ['rolling', 'embargo']:
        results[protocol] = {}
        for month, it, iv in splits(tr[DATE], protocol):
            fit,val = tr.loc[it],tr.loc[iv]
            y = val[Y].to_numpy()
            k = cfg['lots']
            parts = list(partitions(len(val), k, cfg['partitions']))

            def evaluate(p):
                return {k:v for k,v in metrics(y, p, parts, k).items() if k not in ['partitions']}

            raw, shared, meta = compare_propensity(fit,val,fields,cfg)
            rr = meta['proposed_rates']
            w = cfg['normal_weight']
            rr['scenario_blend'] = w*rr['normal'] + (1-w)*rr['elevated']
            scores = {f'uniform_{key}':evaluate(np.full(len(y), r)) for key,r in rr.items()}
            scores.update(pcc=evaluate(raw), shared=evaluate(shared),
                          median_plus_composition=evaluate(reconcile(shared, rr['median'], 1)),
                          oracle_uniform=evaluate(np.full(len(y),y.mean())),
                          oracle_pcc=evaluate(reconcile(raw,y.mean(),1)),
                          oracle_shared=evaluate(reconcile(shared,y.mean(),1)))
            q = real_quant(fit,val,fields,cfg,evaluate)
            results[protocol][month] = dict(scores=scores, propensity=meta, quantification=q)
            print(protocol, month, {n:round(v['mae'],2) for n,v in scores.items()}, flush=True)
    stress = synthetic(*months[:3],fields,cfg)
    args.out.mkdir(parents=True)
    save(args.out / 'results.json', dict(config=cfg, config_sha=sha(args.config),
         sources={str(p):sha(p) for p in [source, book, Path(__file__), Path('src/tadq/research/regime.py')]},
         git=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(), python=platform.python_version(),
         results=results, stress=stress, calibration_common=cal, elapsed_s=perf_counter()-started))
    pd.DataFrame(matrix).to_csv(args.out / 'segment_stability.csv',index=False,mode='x')
    pd.DataFrame(common).to_csv(args.out / 'common_factors.csv',index=False,mode='x')
    lead_signals(months).to_csv(args.out / 'lead_signals.csv',index=False,mode='x')


if __name__ == '__main__':
    main()
