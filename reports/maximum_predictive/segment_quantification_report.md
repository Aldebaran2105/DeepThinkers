# Cuantificación segmentada y auditoría de scores

## Grupos y estimadores

Cinco grupos fijos: tarjeta cero con hasta 6 meses pendientes; tarjeta cero con más de 6 o sin dato de pendientes; uso positivo bajo/alto cortado en la mediana positiva **histórica del fold**; falta monto usado. No se selecciona grupo con Y destino. `MESES_PENDIENTES_MAX` no es fecha de renovación ni permite identificar un préstamo individual. `MTOUSO_TARJETA_RCC` mide monto utilizado, no límite ni capacidad disponible. Se evitó inventar denominadores ENT/RCC o reconstruir secuencias. La [auditoría previa](../grand_final/v2/financial_signal_discovery.md) no encontró aporte material de cruces estructurales a macro común.

DFM/RFF: mismas vistas del principal, momentos por clase y fuente dentro de cada grupo. Se proyecta sobre la dirección de clase, se toma mediana de tasas por fuente y se reconcilia internamente a cada grupo. Tres brazos: directo, cap ±0,30 pp con 25 % del delta y shrinkage `1/(1+rango/0,10)` multiplicativo; con una fuente usa dispersión conservadora equivalente a 0,10. Umbrales de 250 filas por clase y norma 0,10; brazo no soportado vuelve al subagregado EBM. El agregado pondera por masa objetivo, por eso el límite global se conserva para el cap segmentado. La tasa base de cada segmento es la media de EBM+cap, no la tasa general aplicada uniformemente. No se ejecutó una mezcla libre específica por clase nueva: los problemas de identificación regresan al subdividir la muestra.

El brazo jerárquico más barato ajusta interceptos historia mes×grupo penalizados ridge sobre logits EBM, centra por mes y transporta mediana de desviaciones con macro fija. Es un piloto de partial pooling, **no** inferencia bayesiana dinámica ni una prueba de pendientes. Los residuos históricos para ese ajuste son in-sample; solo la evaluación del fold es temporal fuera de muestra. Se excluyó como base para cualquier claim de estabilidad causal.

## Continuous Sweep y linaje

[Kloos et al.](https://doi.org/10.1007/s00357-026-09548-3): promediar ACC integrando sobre umbrales con separación. Aquí aproximación numérica a 201 umbrales, supervivencias gaussianas de logits, dominio fijado por percentiles 2,5/97,5 y diferencia de supervivencias ≥0,12; no usamos su optimizador de fronteras analítico. Median Sweep usa supervivencias empíricas y mediana; TSMax el máximo gap. KDE usa histogramas finos suavizados por Gauss y ML de mezcla discreta; no afirmar equivalencia a KDEy continuo. Bajo shift arbitrario de `P(X|Y)` o scores no gaussianos se pierde identificación. Los controles recuperan tasa conocida con label shift gaussiano.

Las ramas KDE previas no son todas in-sample: `multisource_density.py` ajusta diseño/scorer con historia parcial y guarda reserva. En el nuevo contraste, **mismo scorer** logístico y mismas X destino; se comparan referencias in-fit y reserva 25 % estratificada mes×clase. La transformada histórica sin supervisión ve toda la historia del fold, incluso reserva; el ajuste logístico no ve sus etiquetas. Es holdout emparejado (no K-fold cross-fitting). Tamaños de referencia diferentes impiden atribuir todo el delta a optimismo de scores. RFF del principal no necesita scores EBM in-sample para estimar macro. Este contraste no acusa fuga de etiquetas del principal.

[Errores y contribuciones por grupo](../../experiments/maximum_predictive/segment/segment_errors.csv) · [Soporte/referencias](../../experiments/maximum_predictive/segment/segment_references.csv) · [Estrés](../../experiments/maximum_predictive/segment/stress.csv).

## Diagnóstico de julio (no predictor)

| Grupo | Masa | Real | Principal | Error firmado | Contribución global |
|---|---:|---:|---:|---:|---:|
| Tarjeta cero, pendientes ≤6 | 17,41 % | 24,07 % | 17,67 % | −6,40 pp | −1,11 pp |
| Tarjeta cero, otros pendientes | 53,30 % | 19,00 % | 11,82 % | −7,19 pp | −3,83 pp |
| Uso bajo | 14,58 % | 38,74 % | 25,53 % | −13,21 pp | −1,93 pp |
| Uso alto | 14,71 % | 57,32 % | 37,79 % | −19,52 pp | −2,87 pp |

Los dos grupos con uso aportan ~4,80 pp del error global de −9,74 pp: no es un problema exclusivo de usuarios de tarjeta. El error más grande **por segmento** ocurre en alto uso; la mayor contribución de un solo grupo ocurre en tarjeta cero, pendientes altos/desconocidos. El grupo faltante tiene 2 filas y masa despreciable; no se usa para adaptar. [Deriva por clase](../../experiments/maximum_predictive/segment_drift.csv): en alto uso frente a junio, los desplazamientos de ambos centroides proyectados en la separación equivalen a −31,3 y −22,1 pp; la separación no es nula (0,206). Son proyecciones diagnósticas con etiquetas, no efectos causales ni tasa recuperada. Explican por qué una gran separación no garantiza adaptación válida.

El cap segmentado redujo julio rolling **333,81 → 326,56**, pero el normal empeoró **17,30 → 18,64** y el peor estrés añadió **7,29** MAE. Shrinkage recorta el daño a **5,51** sin revertir la pérdida normal. No se encontró evidencia para excluir fuentes o grupos automáticamente.
