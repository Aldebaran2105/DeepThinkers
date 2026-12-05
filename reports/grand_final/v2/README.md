# Grand Final · Ventaja competitiva 2.0

**Decisión:** conservar EBM + mediana RFF acotada y v7, sin nuevo candidato. La ventaja defendible es separar cuantificación de decisión, probar cuándo el modelo no identifica demanda y demostrar cuándo una política que reduce insuficiencia incurre en más ocio. No equiparar MAE, valor simulado y resultados empresariales.

- Ciencia: [Revolution 2.0](revolution_v2_report.md) · [Señales financieras](financial_signal_discovery.md) · [Contribución científica](scientific_contribution.md).
- Decisión: [Comparación factorial y DRO](decision_intelligence_v2.md) · [Valor de información](value_of_information.md) · [Abstención](reliability_analysis.md).
- Defensa: [Auditoría EBM y tiempos](explainability_audit.md) · [Red team](red_team_report.md) · [Plan presencial](six_hour_final_plan_v2.md) · [Autoevaluación](updated_self_assessment.md).
- Datos agregados: [Tabla maestra](../../../experiments/grand_final/v2/experiment_master.csv) · [Comparación justa](../../../experiments/grand_final/v2/fair_policy_comparison.csv) · [Optimización robusta](../../../experiments/grand_final/v2/robust_optimization_results.csv) · [Manifiesto](../../../artifacts/grand_final/v2/manifest.json).

## Reproducir desde la raíz (PowerShell)

Reutilizar entorno local Python y EBM descritos en [reproducibilidad Grand Final](../reproducibility.md). Usar ruta nueva en cada réplica. Pipeline de investigación, no app ni exportador presencial.

```powershell
$env:PYTHONPATH = 'src'
$env:OPENBLAS_NUM_THREADS = '2'
$env:OMP_NUM_THREADS = '2'
$p = '.\.venv-tadq\Scripts\python.exe'
$out = 'experiments/grand_final/v2-replica'
& $p scripts/grand_final_advantage_models.py --out $out
& $p scripts/grand_final_advantage_decisions.py --in-dir $out --out $out
& $p -m pytest tests -q
```

Conservar cinco folds y semillas históricas. El único acceso a filas se hace sobre entrenamiento histórico autorizado; el decisor lee agregados. Luz verde, revisión y fuera de dominio no son probabilidades de acierto. La segunda laptop y la verificación física offline no se ejecutaron.
