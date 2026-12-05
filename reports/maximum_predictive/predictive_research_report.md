# Maximum Predictive Performance · Reto 3

## Decisión

Conservar EBM + RFF acotada y v7. No sustituir v6 por un experimental de evidencia insuficiente. No se consultó Kaggle, no se usó la cartera de septiembre, no se creó inferencia oficial nueva. Cierre viernes 4 dic. 18:00, interpretado como hora de Lima; investigación iniciada jueves 3 a las 21:22 Lima. [Decisión y huellas](final_selection.md).

## Resultados comparables

| Brazo | MAE rolling | Embargo | Normal |
|---|---:|---:|---:|
| EBM + mediana RFF acotada | 122,80 | 179,63 | 17,30 |
| v7 | 126,07 | 189,00 | 17,06 |
| RFF segmentado con cap | **121,28** | **173,27** | 18,64 |
| RFF segmentado con shrinkage adicional | 121,62 | 175,66 | 18,18 |
| EBM + Revolution delta 25 % | 121,98 | 179,34 | 17,89 |
| Revolution temperado | **120,55** | 179,65 | 21,19 |
| Intercepto segmentado a macro fija | 122,79 | 179,63 | 17,28 |
| TabM a macro EBM+cap | 122,85 | 179,55 | — |
| GMNet diagonal APP, composición fija propia | 304,74 | 297,14 | — |

**Segmentación.** Alto uso tiene el peor sesgo por segmento en julio (−19,52 pp), pero tarjeta cero y pendientes altos/desconocidos aporta más error al total (−3,83 pp). Los dos grupos con uso explican aproximadamente la mitad del sesgo global, no todo. El cap segmentado gana **1,52 / 6,36** MAE rolling/embargo, principalmente en julio; empeora normal **+1,34** y estrés hasta **+7,29**. La composición más sesgada no se vuelve identificable por dividir. [Diagnóstico por grupos](segment_quantification_report.md).

**Revolution.** Replicación de macro con prior Student-t, centro v7, escala 3 pp y 20 filas equivalentes. Mejora rolling apoyada principalmente en julio (333,81 → 319,26) y pierde agosto normal (17,61 → 25,39). El componente evidencial no es nuevo prior: añade likelihood de dos densidades entrenadas, pero depende de su estabilidad. Como mostró la [sensibilidad previa](../grand_final/v2/revolution_v2_report.md), en agosto el prior puede dominar con baja potencia y una densidad mal especificada domina con alta potencia. Mezclar 25 % del delta sin retocar el peso reduce el peor estrés vs principal de +16,46 a +4,11, pero conserva el costo en normal. No se interpretó un mes como orden estable de regímenes.

**Cuantificación alternativa.** Continuous Sweep inspirado, con referencias disjuntas: 125,97 rolling / 180,31 embargo / 70,83 normal. In-fit: 140,88 / 144,12 / 81,27. La diferencia existe; no hay dirección universal ni demostración causal de que toda diferencia provenga del optimismo de ajuste. Median Sweep, TSMax, KDE discretizado y cap regional no justifican despliegue. GMNet diagonal APP perdió frente a historial y control neural de pooling; [resultado completo](direct_quantification_report.md). No se utilizaron lotes oficiales ni datos externos; una bolsa sintética no reemplaza un periodo.

## Matemática micro y simulación de 14 lotes

Para `e_i=p_i−y_i`, con indicadores de inclusión, `E[I_i]=n/N`, `Cov(I_i,I_j)=−n(N−n)/(N²(N−1))` para `i≠j`. Al expandir la varianza de la suma, `Var(E_l)=n(1−n/N)S_e²`, con `S_e²=Σ(e_i−ē)²/(N−1)`. `E[E_l]=n ē`. Se verificó por enumeración exacta de combinaciones. A macro común, minimizar varianza centrada minimiza MSE por lote aleatorio, no MAE en general. El ensamble TabM sirve de contraejemplo empírico: redujo un poco varianza pero no el MAE. La [auditoría OOT](micro.md) separa composición de efectos de sobreajuste; no trata etiquetas de evaluación como predicción.

**Cierre micro con atención (macro v7, no macro del principal).** El único corte con dos meses OOT elegibles, agosto rolling, eligió los pesos prefijados 25/50/25 para v7/EBM/atención. Los otros cuatro usaron los mismos pesos por fallback. El oráculo rolling pasó de **17,743 a 17,711** frente a EBM, pero el MAE operativo pasó de **126,013 a 126,009** y el embargo de **188,986 a 188,989**. No hay mejora práctica ni corrección del error macro de julio. En la auditoría emparejada, AUROC, log-loss y Brier empeoraron fuera de muestra en los 15 pares, y MAE oracular en 11 de 15. El resultado no valida seleccionar el scorer con métricas in-sample.

Simulación: 128 semillas nuevas por fold/escenario para los paneles segmentado y TabM, partir toda la cartera en 20, redondear coherentemente el total y seleccionar 14 posiciones al azar comunes a los brazos. Los porcentajes son frecuencias en pseudo-particiones, no probabilidades reales de clasificar. No se reconstruyen lotes privados. Regret es respecto del mejor brazo observado dentro de su propio panel, no un oráculo competitivo externo; no es comparable sin igualar banco. En los dos meses normales, promedio:

| Brazo | MAE14 | <10 | <15 | <20 | <25 | Mejora al principal |
|---|---:|---:|---:|---:|---:|---:|
| Principal | 17,43 | 0,78 % | 25,78 % | 78,13 % | 98,44 % | — |
| RFF segmentado cap | 18,59 | 0,78 % | 13,67 % | 70,31 % | 96,48 % | 17,19 % |
| RFF segmentado shrinkage | 18,16 | 0,78 % | 16,80 % | 73,05 % | 97,27 % | 20,70 % |
| Revolution mezcla | 17,91 | 0,78 % | 18,36 % | 74,61 % | 98,05 % | 23,83 % |

Resultados limitados por cuatro periodos etiquetados, folds solapados y múltiples rondas de selección sobre la misma historia. El atractivo retrospectivo bajo shocks no permite elegir un candidato para un régimen objetivo desconocido. No se descartaron las familias completas; se descartan estas configuraciones como reemplazos competitivos. TabICL/TabPFN no fueron evaluados por falta de permiso explícito de checkpoints; el hardware local no es el del paper. [Informe de tabulares](foundation_models_report.md).

## Reproducción y artefactos

En la raíz, Git Bash Windows, `PYTHONPATH=src OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2` y el Python local. Usar rutas nuevas para reruns; no sobrescribir los paneles compartidos.

```sh
python scripts/max_segment.py --out experiments/maximum_predictive/segment-replica
python scripts/max_tabm.py --out experiments/maximum_predictive/tabm-replica
python scripts/max_segment_drift.py --out experiments/maximum_predictive/segment-drift-replica.csv
python -m pytest tests -q
```

Consolidado v2: **170 métricas por fold (34 brazos, incluidos controles, × 5 folds)**; preserva el consolidado inicial. Desde la raíz: `python scripts/max_summarize.py --root experiments/maximum_predictive --out experiments/maximum_predictive/consolidated-replica`.

[Registro](hypothesis_registry.md) · [Maestra](../../experiments/maximum_predictive/consolidated-v2/experiment_master.csv) · [Folds](../../experiments/maximum_predictive/consolidated-v2/fold_metrics.csv) · [Macro firmado](../../experiments/maximum_predictive/consolidated-v2/macro_error_analysis.csv) · [Varianza micro](../../experiments/maximum_predictive/consolidated-v2/micro_variance_analysis.csv) · [Simulación 14](../../experiments/maximum_predictive/consolidated-v2/private_evaluation_simulation.csv) · [Pareto histórico](../../experiments/maximum_predictive/consolidated-v2/pareto_candidates.csv) · [Manifiesto](../../experiments/maximum_predictive/consolidated-v2/manifest.json).
