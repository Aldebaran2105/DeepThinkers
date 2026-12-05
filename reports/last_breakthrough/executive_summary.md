# Last Breakthrough · cierre

**Resultado:** se probaron dos restricciones distintas, no se encontró señal incremental fiable ni defecto reproducible del pipeline. No exportar otro candidato.

1. **Información nueva:** variación de un proxy entre meses y días conocidos del horizonte. Los atributos estaban disponibles; lo nuevo fue el uso de sus momentos por dominio y la regla fija de transporte por días, no datos nuevos.
2. **Supuestos:** proxy estable, exclusión, soporte y rango para el puente; intensidad diaria aproximadamente estable para el offset. Rango y residuo se contrastan, estabilidad del estado latente y exclusión no se observan directamente.
3. **Mejora frente al principal:** ninguna. Puente de dominio cae a v7 **126,07 / 189,00**; versión con instrumento RCC **128,19 / 192,41**; offset **126,15 / 185,86**; principal **122,80 / 179,63** (rolling/embargo).
4. **Dónde ayuda:** el offset mejora julio frente a su control cloglog, pero no a la vez junio/agosto; el puente puro funciona en el control sintético, no se activa en un fold real.
5. **Dónde falla:** baja variación ENT, residuo de fuente con el mes de shock, deriva del proxy sin aviso, y cambios invisibles con observables iguales. El calendario no modela shocks ni hábitos de desembolso.
6. **Candidato:** ninguno nuevo; no se abre septiembre. Los cinco folds están reutilizados y no son confirmatorios.
7. **Selección:** EBM + RFF principal, preservar v6; si se incorpora el segmentado ya congelado, sustituir v7 de forma manual. [Decisión](final_decision.md).

## Evidencia y reproducción

[Proxies](proxy_adaptation.md) · [Intensidad](exposure_intensity.md) · [Auditoría financiera](financial_information_audit.md) · [Pipeline](pipeline_audit.md) · [Tabla maestra](../../experiments/last_breakthrough/experiment_master.csv) · [Folds, error firmado, varianza y oráculo](../../experiments/last_breakthrough/fold_metrics.csv).

Se fijaron en [configuración](../../configs/last_breakthrough/protocol.json) semillas, gates y tolerancias antes de ejecutar: mejora mínima 0,5 MAE, deterioro normal máximo 0,5 y evidencia en al menos dos folds que no sean julio, más controles de identificación. Ningún brazo llegó a la decisión de promoción. En 14 pseudo-lotes, 128 semillas compartidas con el principal archivado, el offset promedia **20,75** en normales vs **16,75** principal, **16,89** cloglog sin offset y **16,67** v7. Solo se dispone del agregado por fold del principal, no de diferencias por semilla contra él; las diferencias y frecuencias emparejadas de [private14.csv](../../experiments/last_breakthrough/private14.csv) se calculan contra v7. El estrés también es histórico/sintético, no evaluación oficial ni probabilidad de clasificar.

Desde la raíz, en Git Bash: `PYTHONPATH=src OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2 .venv-tadq/Scripts/python.exe scripts/last_breakthrough.py --out experiments/last_breakthrough-replica`. Usar ruta nueva. Bloque de decisión manual protegido desde las 17:00 Lima (cierre inferido 18:00).
