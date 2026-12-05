import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .data import RESERVED


def safe_ratio(x, y):
    return x.div(y.where(y.gt(0)))


def financial(x):
    x = x.copy()
    for c in ('SALCAP_TOT_RCC', 'SALDO_VIGENTE', 'TICKET_PROMEDIO_DESEM_ENT_ULTTOTAL'):
        x[f'{c}_INGRESO_MENSUAL'] = safe_ratio(x[c], x.INGRESO)
    x['INGRESO_AUSENTE'] = x.INGRESO.isna().astype(float)
    x['AVANCE_NEGATIVO'] = x.AVANCE_MONTO_MAX.lt(0).astype(float)
    x['HIST_ENT_AUSENTE'] = x.ANTIGUEDAD_PRIMER_DESEM_ENT.isna().astype(float)
    return x


def inputs(frame, features, mode='raw'):
    if set(features) & RESERVED:
        raise ValueError('Variable reservada en predictores')
    x = frame.loc[:, list(features)]
    if mode == 'financial':
        return financial(x)
    if mode == 'no_proxy':
        return x.drop(columns=['ANTIGÜEDAD_SF'], errors='ignore')
    if mode == 'no_demographics':
        return x.drop(columns=['GENERO', 'EDAD', 'ESTADO_CIVIL', 'TIPO_VIVIENDA', 'NIVEL_EDUCATIVO'], errors='ignore')
    if mode != 'raw':
        raise ValueError('Modo de variables desconocido')
    return x


def prepare(x, categories, name, vocab=None):
    cats = [c for c in categories if c in x]
    x = x.copy()
    for c in cats:
        if name == 'lightgbm':
            x[c] = pd.Categorical(x[c], categories=vocab[c])
        else:
            x[c] = x[c].astype('string').fillna('__TADQ_MISSING__').astype(object)
    return x


def fit_model(name, x, y, categories, cfg):
    cats = [c for c in categories if c in x]
    vocab = {c: sorted(x[c].dropna().unique()) for c in cats}
    args = cfg[name]
    if name == 'logistic':
        preprocessing = ColumnTransformer([
            ('num', make_pipeline(SimpleImputer(strategy='median', add_indicator=True, keep_empty_features=True),
                                  StandardScaler()), [c for c in x if c not in cats]),
            ('cat', OneHotEncoder(handle_unknown='ignore'), cats)])
        model = make_pipeline(preprocessing, LogisticRegression(**args, random_state=cfg['seed']))
    elif name == 'catboost':
        from catboost import CatBoostClassifier
        model = CatBoostClassifier(**args, cat_features=cats, random_seed=cfg['seed'],
                                   verbose=False, thread_count=cfg['threads'], allow_writing_files=False)
    elif name == 'lightgbm':
        from lightgbm import LGBMClassifier
        model = LGBMClassifier(**args, random_state=cfg['seed'], deterministic=True,
                               force_col_wise=True, n_jobs=cfg['threads'], verbosity=-1)
    else:
        raise ValueError('Modelo desconocido')
    model.fit(prepare(x, cats, name, vocab), y)
    return model, vocab


def predict(model, vocab, name, x, categories):
    return np.asarray(model.predict_proba(prepare(x, categories, name, vocab))[:, 1])
