# Reproducción de la entrega Reto 3

Desde la raíz (ejemplo Git Bash), Python 3.12. Colocar los archivos oficiales en `datos/` sin modificarlos. No compartir el entrenamiento, la cartera, el mapa, los modelos ni los CSV locales por Git.

```bash
python -m venv .venv-tadq
source .venv-tadq/Scripts/activate
python -m pip install -r requirements-win-py312.txt
export PYTHONPATH=src OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2
python -m pytest -q
python scripts/deliver_tadq.py train --out submissions/my-run --artifacts artifacts/my-run
python scripts/competitive.py --out experiments/my-run
python scripts/summarize_competitive.py --run experiments/my-run --out experiments/my-summary
python scripts/macro_scenarios.py --manifest artifacts/my-run/manifest.json --out experiments/my-scenarios.csv
python scripts/temporal_sensitivity.py --out experiments/my-temporal.csv
python scripts/check_portfolio_quality.py --out experiments/my-quality.json
python scripts/operational_frontier.py --summary experiments/my-summary --out experiments/my-pareto.csv
```

Para reanudar el benchmark interrumpido, misma salida más `--resume`; el código, configuración y hashes de las entradas deben coincidir. Cada fold completo se guarda atómicamente. Si se corrige código, usar una salida nueva. Los modelos serializados con joblib solo se cargan de una fuente local de confianza.

El resumen completo exige nueve folds (3 rolling, 2 embargo, 4 LOMO). Para congelar la selección con los cinco folds cronológicos, usar `summarize_competitive.py` con `--selection-only` en una ruta distinta. LOMO se consulta como diagnóstico fuera del selector.

Para reproducir el cierre si se mantienen v6 y mediana, repetir `train` en otra salida y congelar ambos CSV solo si coinciden **byte a byte**:

```bash
python scripts/deliver_tadq.py train --out submissions/my-replica --artifacts artifacts/my-replica
python scripts/finalize_delivery.py --original artifacts/my-run --replication artifacts/my-replica \
  --benchmark experiments/my-summary --artifacts artifacts/my-final --out submissions/my-final
python scripts/competitive_figures.py --summary experiments/my-summary --manifest artifacts/my-final/manifest.json \
  --scenarios experiments/my-scenarios.csv --out experiments/my-figures
```

```bash
python scripts/deliver_tadq.py predict --model artifacts/my-run/model.joblib --method v6 \
  --input datos/prueba.csv --template datos/plantilla_envio_reto3.csv \
  --mapping datos/mapa_lotes_reto3.csv --out submissions/my-verified.csv --competition
python scripts/deliver_tadq.py validate --input submissions/my-verified.csv \
  --template datos/plantilla_envio_reto3.csv --mapping datos/mapa_lotes_reto3.csv
```

Para otra cartera **del mismo corte** se omite `--competition` y se proporcionan cartera, mapa y plantilla compatibles con su propio número y tamaños de lotes. Los tipos incompatibles y columnas faltantes o extras se rechazan; las categorías nuevas y valores faltantes se procesan por las transformaciones ajustadas (no se inventa una columna ausente). Para otro punto en el tiempo, reentrenar con historia permitida y registrar el corte y rezagos; el artefacto congelado no se aplica silenciosamente a otro mes.
