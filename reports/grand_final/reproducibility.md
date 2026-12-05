# Reproducción local · Windows

Desde la raíz, PowerShell, reutilizar `.venv-tadq` con Python 3.12.3. `requirements-win-py312.txt` fija el entorno base; EBM usa `interpret-core==0.7.6` local en `artifacts/acceleration/deps-ebm`. En otra laptop, preparar previamente un wheelhouse autorizado y ejecutar `python -m pip install --no-index --find-links <wheelhouse> -r requirements-win-py312.txt`. Replicar el directorio local de EBM desde su origen aprobado. No se preparó ni verificó un wheelhouse completo en otra laptop; llevar dos entornos probados, no asumir que un venv trasladado arranca.

```powershell
$p = '.\.venv-tadq\Scripts\python.exe'
$env:PYTHONPATH = 'src'
$env:OPENBLAS_NUM_THREADS = '2'
$env:OMP_NUM_THREADS = '2'
& $p scripts/grand_final_research.py --out experiments/grand_final/repro-research
& $p scripts/grand_final_controls.py --out experiments/grand_final/repro-synthetic.csv
& $p scripts/grand_final_decisions.py --out experiments/grand_final/repro-decisions
& $p scripts/grand_final_audit.py --research experiments/grand_final/repro-research --out artifacts/grand_final/repro --tables experiments/grand_final/repro-tables
& $p -m pytest tests -q
```

La decisión simulada consume la prevalencia agregada de los cuatro cortes y tasas congeladas del benchmark competitivo; no necesita registros individuales. El benchmark nuevo lee únicamente entrenamiento histórico y diccionario. La auditoría lee CSV de entrega para validar formato y total y comprueba hashes de archivos congelados; no ejecuta inferencia oficial. El sandbox de investigación no es un CLI de producción.

La [entrega histórica](../final_competitive_research/research_report.md#reproducción-de-entrega) documenta entrenamiento, inferencia y exportación anterior de competición; no es un paso necesario para reproducir Grand Final. No hay comando para lanzar un MVP porque no se construyó antes de la jornada. Usar rutas nuevas y no cargar artefactos serializados de procedencia desconocida.
