# TADQ v7 · Resumen ejecutivo

**Recomendación: probar v7 completo como siguiente envío manual.** Estima **13 319 clientes (19,5153 %)** en octubre, frente a los 13 012 de v6. El CSV tiene los 20 lotes, pasó la validación independiente y dos entrenamientos lo reprodujeron byte a byte. v6 queda intacto.

| Métrica por lote | v6 | v7 |
|---|---:|---:|
| MAE rolling medio | 131,31 | **126,07** |
| Peor mes | **343,99** | 344,09 |
| MAE medio con embargo | **188,47** | 189,00 |
| MAE oracular medio | 18,00 | **17,89** |
| MAE medio, estrés de calidad | 779,42 | **134,67** |

La modificación principal separa calidad de datos y demanda. v6 confundía la ausencia estructural de variables con una señal financiera y llegó al **88,19 %** en el escenario reproducido. v7 vuelve a una mediana histórica uniforme de **18,21 %** si detecta ese fallo y limita el transporte de la composición cuando la calidad es intermedia. No aumenta la demanda como reacción automática al drift. En limpio, el beneficio de MAE histórico se concentra en agosto y viene principalmente del ancla macro Huber, no de las interacciones.

**Límites:** julio sigue sin explicarse de forma predictiva y el peor mes no mejora. La reparación se comprobó bajo perturbaciones controladas, no en nuevos periodos. El **29,50 público de v6** solo se registró; no se estimó dirección de error ni se ajustó el candidato a ese score. El público de v7 y el privado de ambos siguen desconocidos.

[Informe técnico](tadq_v7_technical_report.md) · [Tabla maestra](../experiments/v7-summary-v1/experiment_master.csv) · [CSV local](../submissions/tadq_v7_primary.csv)
