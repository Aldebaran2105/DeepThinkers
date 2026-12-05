import csv
import io
import json
import re
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from scipy.stats import ks_2samp
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


TRAIN_ROOT = Path("/opt/ml/input/data/development")
MODEL_ROOT = Path("/opt/ml/model")
PROCESS_ROOT = Path("/opt/ml/processing")
METADATA = ["as_of", "label_available_at", "lot", "target"]
PROBABILITY = "p_demanda"
FORBIDDEN = {
    "id", "id_registro", "id_lote", "record_id", "customer_id", "tenant_id",
    "fecha", "date", "event_time", "feature_event_time", "row_order",
    "row_number", "orden", "lote", "index", "total_estimado", PROBABILITY,
    "sexo", "genero", "estado_civil", "raza", "etnia", "religion", "discapacidad",
}


def validated_schema(payload):
    if set(payload) != {"numeric", "categorical"}:
        raise ValueError("Esquema requerido: numeric y categorical.")
    if any(not isinstance(payload[kind], list) for kind in payload):
        raise ValueError("Listas de variables inválidas.")
    columns = payload["numeric"] + payload["categorical"]
    if not columns or any(
        not isinstance(column, str)
        or not re.fullmatch(r"[a-z_][a-z_0-9]{0,62}", column)
        or column in FORBIDDEN.union(METADATA)
        or column.startswith(("id_", "fecha_", "date_", "lote_", "orden_", "target_"))
        or column.endswith(("_id", "_date", "_fecha", "_order"))
        for column in columns
    ) or len(set(columns)) != len(columns):
        raise ValueError("Lista de variables predictoras inválida.")
    return payload


def feature_columns(schema):
    return schema["numeric"] + schema["categorical"]


def clean_features(frame, schema):
    features = frame.loc[:, feature_columns(schema)].copy()
    for column in schema["numeric"]:
        features[column] = pd.to_numeric(features[column], errors="raise").astype(float)
        if np.isinf(features[column]).any():
            raise ValueError("Variable numérica infinita.")
    for column in schema["categorical"]:
        strings = features[column].astype("string")
        if strings.str.contains(r"[\r\n]", regex=True, na=False).any():
            raise ValueError("Saltos de línea en variable categórica.")
        features[column] = strings.astype(object).where(strings.notna(), np.nan)
    return features


def named_csv(path, columns):
    frame = pd.read_csv(path, dtype="string", keep_default_na=False, na_values=[""])
    if set(frame) != set(columns) or frame.empty:
        raise ValueError("El CSV está vacío o tiene un esquema inesperado.")
    return frame.loc[:, columns]


def unheaded_csv(path, columns):
    with path.open(newline="", encoding="utf-8") as stream:
        return unheaded_stream(stream, columns)


def unheaded_stream(stream, columns):
    rows = list(csv.reader(stream, strict=True))
    if not rows or any(len(row) != len(columns) for row in rows):
        raise ValueError("Registros CSV vacíos o con ancho inválido.")
    return pd.DataFrame(rows, columns=columns).replace("", np.nan)


def development(path, schema, train_before, tune_before, label_cutoff):
    frame = named_csv(path, feature_columns(schema) + METADATA)
    start = pd.Timestamp(train_before, tz="UTC")
    stop = pd.Timestamp(tune_before, tz="UTC")
    available = pd.Timestamp(label_cutoff, tz="UTC")
    if not start < stop <= available:
        raise ValueError("Se requiere corte de entrenamiento < fin de tuning <= corte de etiquetas.")
    for name in ("as_of", "label_available_at"):
        frame[name] = pd.to_datetime(frame[name], format="ISO8601", utc=True)
    if (frame["as_of"].isna().any() or frame["label_available_at"].isna().any()
            or frame["label_available_at"].lt(frame["as_of"]).any()
            or not frame["target"].isin(["0", "1"]).all()
            or frame["lot"].isna().any() or frame["lot"].str.strip().eq("").any()):
        raise ValueError("Metadatos históricos o etiquetas inválidos.")
    train = frame.loc[frame["as_of"].lt(start) & frame["label_available_at"].lt(start)]
    eligible = frame["as_of"].ge(start) & frame["as_of"].lt(stop)
    if frame.loc[eligible, "label_available_at"].gt(available).any():
        raise ValueError("Hay lotes de validación sin etiquetas completas al corte.")
    valid = frame.loc[eligible]
    if train["target"].nunique() != 2 or valid.empty:
        raise ValueError("Se requiere historia con ambas clases y validación etiquetada.")
    return train, valid


def pipeline(schema, strength):
    numeric = make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True), StandardScaler())
    categorical = make_pipeline(
        SimpleImputer(strategy="constant", fill_value="__missing__", keep_empty_features=True),
        OneHotEncoder(handle_unknown="ignore", min_frequency=5),
    )
    transform = ColumnTransformer([
        ("numeric", numeric, schema["numeric"]),
        ("categorical", categorical, schema["categorical"]),
    ])
    return make_pipeline(transform, LogisticRegression(C=strength, max_iter=400, random_state=2026))


def count_mae(valid, probabilities):
    evaluation = valid.loc[:, ["as_of", "lot"]].assign(
        actual=valid["target"].astype(int), predicted=probabilities,
    )
    totals = evaluation.groupby(["as_of", "lot"], sort=False)[["actual", "predicted"]].sum()
    rounded = np.floor(totals["predicted"] + 0.5)
    return float(np.abs(totals["actual"] - rounded).mean())


def train_job(train_root=TRAIN_ROOT, model_root=MODEL_ROOT, hyperparameters=None):
    if hyperparameters is None:
        path = Path("/opt/ml/input/config/hyperparameters.json")
        hyperparameters = json.loads(path.read_text(encoding="utf-8"))
    schema = validated_schema(json.loads((train_root / "schema.json").read_text(encoding="utf-8")))
    train, valid = development(
        train_root / "history.csv", schema, hyperparameters["train_before"],
        hyperparameters["tune_before"], hyperparameters["label_cutoff"],
    )
    strength = float(hyperparameters.get("C", "1"))
    if not np.isfinite(strength) or not 0.0001 <= strength <= 100:
        raise ValueError("Regularización fuera de rango.")
    scorer = pipeline(schema, strength)
    scorer.fit(clean_features(train, schema), train["target"].astype(int))
    validation_probabilities = scorer.predict_proba(clean_features(valid, schema))[:, 1]
    model_root.mkdir(parents=True, exist_ok=True)
    joblib.dump({"scorer": scorer, "schema": schema}, model_root / "model.joblib")
    print(f"count_mae={count_mae(valid, validation_probabilities):.8f}", flush=True)


def predict(frame, model):
    return model["scorer"].predict_proba(clean_features(frame, model["schema"]))[:, 1]


def application(model):
    from flask import Flask, Response, request

    app = Flask(__name__)
    columns = feature_columns(model["schema"])

    @app.get("/ping")
    def health():
        return Response("ok", mimetype="text/plain")

    @app.get("/execution-parameters")
    def parameters():
        return {"MaxConcurrentTransforms": 1, "BatchStrategy": "MULTI_RECORD", "MaxPayloadInMB": 6}

    @app.post("/invocations")
    def invoke():
        if request.mimetype != "text/csv":
            return Response("Formato esperado: text/csv.", status=415, mimetype="text/plain")
        try:
            frame = unheaded_stream(io.StringIO(request.get_data().decode("utf-8")), columns)
            output = "\n".join(format(score, ".12g") for score in predict(frame, model)) + "\n"
        except (ValueError, UnicodeError, csv.Error):
            return Response("Lote inválido.", status=400, mimetype="text/plain")
        return Response(output, mimetype="text/csv")

    return app


def serve():
    from waitress import serve as run

    model = joblib.load(MODEL_ROOT / "model.joblib")
    run(application(model), host="0.0.0.0", port=8080, threads=2, max_request_body_size=6 * 1024 * 1024)


def drift_report(reference, cohort, schema):
    left = clean_features(reference, schema)
    right = clean_features(cohort, schema)
    report = {}
    for name in feature_columns(schema):
        missing_change = float(right[name].isna().mean() - left[name].isna().mean())
        base = left[name].dropna()
        current = right[name].dropna()
        method = "ks" if name in schema["numeric"] else "total_variation"
        distance = None
        if not base.empty and not current.empty:
            if method == "ks":
                distance = float(ks_2samp(base, current, method="asymp").statistic)
            else:
                first = base.value_counts(normalize=True)
                second = current.value_counts(normalize=True)
                distance = float(0.5 * first.subtract(second, fill_value=0).abs().sum())
        report[name] = {
            "method": method,
            "distance": distance,
            "missing_rate_change": missing_change,
            "alert": (distance is not None and distance >= 0.10) or abs(missing_change) >= 0.05,
        }
    return report


def processing_job(root=PROCESS_ROOT, expected_rows=68000, joined=False):
    schema = validated_schema(json.loads((root / "schema" / "schema.json").read_text(encoding="utf-8")))
    columns = feature_columns(schema)
    base = unheaded_csv(root / "reference" / "features.csv", columns)
    current = unheaded_csv(root / "cohort" / "features.csv", columns)
    prediction_columns = columns + [PROBABILITY] if joined else [PROBABILITY]
    results = unheaded_csv(root / "predictions" / "features.csv.out", prediction_columns)
    if len(current) != expected_rows or len(results) != expected_rows:
        raise ValueError("El número de predicciones y clientes debe coincidir con la cohorte esperada.")
    probabilities = pd.to_numeric(results[PROBABILITY], errors="raise")
    if probabilities.isna().any() or not probabilities.between(0, 1).all():
        raise ValueError("Probabilidades faltantes o fuera de rango.")
    out = root / "output"
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps({
        "reference_rows": len(base),
        "cohort_rows": len(current),
        "expected_demand": round(float(probabilities.sum()), 2),
        "mean_demand_probability": round(float(probabilities.mean()), 6),
        "feature_drift": drift_report(base, current, schema),
    }, allow_nan=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    try:
        match sys.argv[1:]:
            case ["train"]:
                train_job()
            case ["serve"]:
                serve()
            case ["drift", count, joined]:
                processing_job(expected_rows=int(count), joined=joined == "1")
            case _:
                raise ValueError("Operación desconocida.")
    except Exception:
        sys.exit("El trabajo falló. Verifica contrato, datos y artefactos sin imprimir registros.")
