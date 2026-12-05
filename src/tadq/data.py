from hashlib import file_digest
from pathlib import Path
import subprocess

import numpy as np
import pandas as pd

ID, DATE, Y, LOT = 'ID_REGISTRO', 'FECHA', 'TARGET', 'ID_LOTE'
VALUE = 'TOTAL_ESTIMADO'
CATS = ('PEOR_CALIFICACION_RCC_ULT12M', 'GENERO', 'ESTADO_CIVIL',
        'TIPO_VIVIENDA', 'NIVEL_EDUCATIVO')
RESERVED = {ID, DATE, Y, LOT, VALUE}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as f:
        return file_digest(f, 'sha256').hexdigest()


def read_frame(path, features, categories, labeled):
    types = {ID: 'string', DATE: 'string', **{c: 'string' for c in categories}}
    frame = pd.read_csv(path, dtype=types, keep_default_na=False, na_values=['', 'NA'])
    expected = set(features) | {ID, DATE} | ({Y} if labeled else set())
    require(set(frame) == expected and not frame.empty, 'Esquema inesperado o cartera vacía')
    require(frame[ID].notna().all() and frame[ID].str.strip().ne('').all() and frame[ID].is_unique,
            'ID de registro nulo, vacío o duplicado')
    dates = pd.to_datetime(frame[DATE], format='%Y-%m-%d', errors='coerce')
    require(dates.notna().all() and dates.dt.is_month_end.all(), 'FECHA debe ser fin de mes')
    frame[DATE] = dates
    for c in features:
        if c not in categories:
            try:
                frame[c] = pd.to_numeric(frame[c], errors='raise').astype(float)
            except (TypeError, ValueError):
                raise ValueError(f'Tipo numérico inválido: {c}') from None
            require(not np.isinf(frame[c]).any(), f'Infinito: {c}')
    if labeled:
        require(frame[Y].isin([0, 1]).all(), 'TARGET no binario o ausente')
        frame[Y] = frame[Y].astype('int8')
    return frame


def lots_for(frame, mapping, template, expected=None):
    require(list(mapping) == [ID, LOT] and list(template) == [LOT, VALUE], 'Esquema de lotes')
    require(mapping.notna().all().all() and template[LOT].notna().all() and
            mapping[ID].is_unique and template[LOT].is_unique and
            mapping[LOT].str.strip().ne('').all(), 'Claves de lotes inválidas')
    require(set(frame[ID]) == set(mapping[ID]), 'El mapa no cubre exactamente prueba')
    require(set(mapping[LOT]) == set(template[LOT]), 'Lotes no coinciden con plantilla')
    lookup = {k: i for i, k in enumerate(template[LOT])}
    labels = frame[ID].map(mapping.set_index(ID)[LOT]).map(lookup).to_numpy(dtype=int)
    sizes = np.bincount(labels, minlength=len(lookup))
    if expected:
        require(len(sizes) == expected['lots'] and
                ((sizes >= expected['min_size']) & (sizes <= expected['max_size'])).all(),
                'Tamaños fuera del contrato de competencia')
    return labels


def read_lots(data, frame, expected=None):
    mapping = pd.read_csv(data / 'mapa_lotes_reto3.csv', dtype='string')
    template = pd.read_csv(data / 'plantilla_envio_reto3.csv', dtype={LOT: 'string'})
    return lots_for(frame, mapping, template, expected), template


def load_competition(data, expected):
    book = pd.read_excel(data / 'diccionario.xlsx', sheet_name='Diccionario', skiprows=5)
    features = tuple(c for c in book['Variable'] if c not in RESERVED)
    require(len(set(features)) == len(features) and set(CATS) <= set(features), 'Diccionario inválido')
    train = read_frame(data / 'entrenamiento.csv', features, CATS, True)
    test = read_frame(data / 'prueba.csv', features, CATS, False)
    require(train[DATE].max() < test[DATE].min(), 'Prueba no es posterior a train')
    require(not train[ID].isin(test[ID]).any(), 'Registros compartidos train/test')
    lots, _ = read_lots(data, test, expected)
    return train, test, features, lots


def verify_private_git(data):
    paths = [str(data / name) for name in ('entrenamiento.csv', 'prueba.csv', 'mapa_lotes_reto3.csv')]
    ignored = subprocess.run(['git', 'check-ignore', '--', *paths], capture_output=True, text=True, check=True)
    require(len(ignored.stdout.splitlines()) == len(paths), 'Algún CSV privado no está ignorado')
