# T005 · Optimización de la composición por lote

Se separaron propensión y nivel de demanda. Cada scorer se comparó sin ajustar, a tasa de v6, a mediana histórica, y a tasa observada **solo como oráculo**. Se evaluaron lineal compartida, extensión spline sobre siete variables financieras, CatBoost, LightGBM, promedio simple de logits y BCE + Huber agregado. No se ajustaron pesos con etiquetas del fold. ECE usa diez intervalos de igual ancho en [0,1]; la resolución es la varianza ponderada de tasas observadas entre bins. La intersección interés financiero/predictibilidad no permite imponer monotonicidad sin confirmación (p. ej., más uso puede indicar necesidad de liquidez o saturación de deuda).

**Referencias de información.** Para un residual fijo `eᵢ = yᵢ − pᵢ` y un lote aleatorio de tamaño `m` sin reemplazo, `Var(Σ eᵢ) = m(N−m)/(N−1) · Var_N(e)`. El oráculo centrado produce MAE normal aproximado **16,88 / 19,16 / 17,19**; el MAE observado en las diez particiones fue **17,00 / 19,77 / 17,21**. Esto mide la distribución sobre particiones dadas etiquetas fijas, no el ruido futuro. Se compara aparte con simulaciones Bernoulli independientes con p heterogénea o uniforme. Con tasa uniforme y total fijo, los lotes tienen conteos hipergeométricos; la versión heterogénea no se obtiene sustituyendo su varianza por la fórmula hipergeométrica. Se informa error Monte Carlo; no mide incertidumbre temporal ni error de estimación de p. [Sensibilidad y aproximación](../experiments/temporal-sensitivity-v2.csv) · [Simulación](../experiments/competitive-summary-v2/micro_limit.csv).

No se presenta un modelo de un solo scorer como límite de Bayes, ni el MAE simulado bajo independencia como meta garantizada. La separación global/micro permite reconocer cuándo una mejora en Brier, PR-AUC o AUC no compensa complejidad. Para ampliar búsqueda harían falta ganancias superiores a 0,5 por lote y consistentes entre cortes, no una victoria aislada.

| Scorer con tasa oráculo | Junio | Julio | Agosto | Media |
|---|---:|---:|---:|---:|
| v6 | 17,00 | 19,77 | 17,21 | 18,00 |
| Uniforme | 17,60 | 21,11 | 18,72 | 19,14 |
| CatBoost | 17,08 | 19,20 | 17,11 | 17,80 |
| LightGBM | 17,26 | 19,26 | 17,15 | 17,89 |
| Splines | 17,12 | 19,69 | 17,15 | 17,98 |
| Ensemble | 17,08 | 19,44 | 17,14 | 17,89 |
| BCE + Huber agregado | 17,08 | 19,82 | 17,23 | 18,04 |

CatBoost mejora 0,57 en julio a tasa oráculo, pero empeora junio y solo mejora 0,10 en agosto. Su ganancia media de 0,20 no justifica promoverlo. No se escaló a EBM, expertos, restricciones monotónicas ni mallas de hiperparámetros. Más complejidad sigue siendo una hipótesis, no una ruta medida hacia MAE <15.

LightGBM mejora el AUC y AP medios a **0,724 / 0,424** frente a **0,713 / 0,407** de v6; su mejora oracular media es solo **0,10** clientes. En julio, v6 tiene su mayor AUC (0,726) y su peor ECE (10,06 pp; junio 1,08, agosto 1,66). La diferencia es precisamente la que un selector por AUC pasaría por alto.
