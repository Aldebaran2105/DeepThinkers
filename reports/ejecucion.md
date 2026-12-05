# Ejecución local en Windows

Desde Bash, con Python 3.12 (verificado con 3.12.3):

```bash
py -3.12 -m venv .venv-tadq
P=.venv-tadq/Scripts/python.exe
$P -m pip install -r requirements-win-py312.txt
export PYTHONPATH=src OPENBLAS_NUM_THREADS=4 OMP_NUM_THREADS=4
$P -m pytest -q
$P -m tadq.benchmark --out experiments/mi-dev.json
$P -m tadq.benchmark --stage confirm --selection experiments/mi-dev.json --out experiments/mi-confirm.json
$P -m tadq.benchmark --protocol embargo --stage transfer --out experiments/mi-embargo.json
$P -m tadq.benchmark --protocol lomo --stage transfer --out experiments/mi-lomo.json
```

Cada ejecución exige un archivo nuevo. Los JSON locales guardan SHA-256 de datos, configuración y código, referencia Git, agregados por mes/semilla, tiempos y selección. No contienen filas ni scores individuales. Los seis y catorce lotes de sensibilidad son una partición complementaria simulada, no una identificación del leaderboard. El MAE primario usa conteos esperados; también queda el MAE redondeado, con mayores residuos y suma redondeada preservada.

Rolling retrospectivo admite el corte inmediatamente anterior; embargo lo excluye (junio no tiene fold evaluable). LOMO usa meses futuros respecto de algunos folds y no sirve para seleccionar un pronosticador cronológico. Agosto no es ciego: su prevalencia ya se conocía; su evaluación se ejecuta después de fijar la selección de desarrollo. Los hashes impiden cambiar inadvertidamente código, datos o configuración entre ambos pasos.

Las filas del test se leen para el contrato y los fingerprints; no se entrenan modelos con sus variables ni se construyen predicciones oficiales durante el benchmark.

## Inferencia local, separada del benchmark

Tras revisar la confirmación y decidir qué etiquetas estaban disponibles, usar el candidato congelado. `--embargo 1` excluye agosto al producir para el corte septiembre; `--embargo 0` reproduce el supuesto retrospectivo del concurso. El artefacto local restringe la inferencia al mes declarado y conserva el esquema. Cargar solo artefactos de confianza (joblib puede ejecutar código al deserializar).

```bash
$P scripts/frozen_pipeline.py train --selection experiments/mi-dev.json --target-month 2025-09 --embargo 1 --output artifacts/mi-modelo.joblib
$P scripts/frozen_pipeline.py predict --artifact artifacts/mi-modelo.joblib --input datos/prueba.csv --lot-map datos/mapa_lotes_reto3.csv --template datos/plantilla_envio_reto3.csv --competition --output submissions/mi-envio.csv
```

Son comandos manuales. No hay integración con la API de Kaggle. Para otro número/tamaño de lotes, pasar mapa y plantilla correspondientes y omitir `--competition`.
