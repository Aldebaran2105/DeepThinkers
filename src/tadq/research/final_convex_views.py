"""Historical multisource representations and common v7 micro scores for A/D."""
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from scipy.special import expit
from sklearn.kernel_approximation import RBFSampler
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import OneHotEncoder

from tadq.data import DATE, Y
from tadq.research.regime import fit_shared
from tadq.research.v7 import controlled_rate, fit_design, matrix, quality


def moments(x, target, y, groups):
    centroids = []
    for label in (0, 1):
        rows = [x[(y == label) & (groups == g)] for g in np.unique(groups)]
        if any(not r.shape[0] for r in rows):
            raise ValueError('Missing historical class-month cell')
        centroids.append(np.stack([np.asarray(r.mean(axis=0)).ravel() for r in rows]))
    return *centroids, np.asarray(target.mean(axis=0)).ravel()


def prepare(train, target, fields, v7, views, seed, ref_fraction):
    """Compute target moments from unlabeled features; supervised maps use split history."""
    y = train[Y].to_numpy()
    g, months = pd.factorize(train[DATE].dt.strftime('%Y-%m'), sort=True)
    d = fit_design(train, fields, v7)
    a, b = (np.column_stack(matrix(d, frame)) for frame in (train, target))
    beta, alpha = fit_shared(a, y, g, c=v7['C'])
    z = b @ beta
    hist = np.bincount(g, weights=y) / np.bincount(g)
    weight = quality(d, target, v7)['weight']
    anchor = controlled_rate(hist, np.array([expit(z+h).mean() for h in alpha]), weight, .005, .12)
    raw = expit(z + np.median(alpha))

    s, t = [], []
    for cols in views.values():
        ix = [d['nums'].index(c) for c in cols]
        ix += [i + len(d['nums']) for i in ix]
        rff = RBFSampler(gamma=.5/len(cols), n_components=32, random_state=seed)
        s.append(rff.fit_transform(a[:, ix]))
        t.append(rff.transform(b[:, ix]))
    reps = {'rff': moments(np.column_stack(s), np.column_stack(t), y, g)}

    ix, ref = train_test_split(np.arange(len(y)), stratify=g*2 + y,
                               test_size=ref_fraction, random_state=seed)
    dh = fit_design(train.iloc[ix], fields, v7)
    fit, refs, val = (np.column_stack(matrix(dh, f)) for f in (train.iloc[ix], train.iloc[ref], target))
    beta, alpha = fit_shared(fit, y[ix], g[ix], c=.02)
    cuts = np.quantile(expit(fit @ beta), np.linspace(0, 1, 13)[1:-1])
    eye = np.eye(12)

    def score_repr(x):
        p = expit(x @ beta + np.median(alpha))
        return np.c_[p, eye[np.searchsorted(cuts, p)]]

    reps['logistic'] = moments(score_repr(refs), score_repr(val), y[ref], g[ref])
    lgb = LGBMClassifier(n_estimators=60, num_leaves=12, min_child_samples=200,
                         n_jobs=2, verbosity=-1, random_state=seed).fit(fit, y[ix])

    def leaves(x):
        return lgb.booster_.predict(x, pred_leaf=True)

    enc = OneHotEncoder(handle_unknown='ignore').fit(leaves(fit))
    reps['leaves'] = moments(enc.transform(leaves(refs)), enc.transform(leaves(val)), y[ref], g[ref])
    return reps, months, raw, anchor, weight
