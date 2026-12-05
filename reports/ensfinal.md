# Final Ensemble Optimization

Inicio 16:56 Lima. Cinco líneas paralelas con archivos históricos y una hebra por línea. Referencia operativa: **122,55 rolling / 179,89 embargo / 16,75 normal** en MAE14 entero, 128 particiones comunes (81927–82054). No equiparar este panel con MAE20 continuo ni tratar particiones como meses independientes. Sin Kaggle, septiembre para selección ni pesos aprendidos sobre el corte evaluado. 49 huellas y cuatro CSV de 20 lotes revalidados. `artifacts/FINAL_ENSEMBLE_UPLOAD/` queda reservada para CSV nuevos defendibles.

- A: mediana de una mezcla de distribuciones, no promedio de puntuaciones ni escenario con probabilidad inferida.
- B: combinación robusta por familias, con control de multiplicidad y pesos fuera de muestra si la historia lo permite.
- C: complementariedad residual a macro fija; excluir duplicados de la ronda micro.
- D: decisión robusta frente a incertidumbre en pesos; distinguir objetivo teórico y MAE realizado.
- E: fuente independiente de evidencia, sin ajuste retrospectivo al destino.

No promover una mejora exclusiva de julio, una corrección de tasa arbitraria o una ganancia puramente oracular. Validación 17:25, generación/reproducción 17:35 si procede, entrega manual desde 17:45 como máximo; cierre 18:00 Lima (inferida por sede).

**D · Decisión robusta.** En los cinco cortes y 128 particiones comunes, manteniendo la misma asignación uniforme, DRO bajó levemente su propio riesgo esperado de peor caso, pero elevó el MAE14 realizado a **123,28 rolling / 180,29 embargo** frente a **123,18 / 180,25** del total del principal y **122,93 / 179,46** de la mezcla con pesos iguales. Los dos cortes de julio quedan fuera del rango de los totales de las familias archivadas; reponderar no corrige ese sesgo compartido. Los resultados de shocks sintéticos son esperanzas condicionales, no realizaciones emparejadas. Réplica con tablas idénticas byte a byte; no promover. [Informe](../experiments/ensfinal/d/report.md).

**C · Covarianza residual.** El ensamble OOT de varianza centrada ya se había evaluado. El contraste nuevo fijó la macro del principal y mezcló 25 % de la asignación v7: **+0,0110 rolling / +0,0022 embargo** en MAE14 entero. Una mezcla pequeña favorece la pérdida cuadrática exacta, pero las 128 particiones invierten el signo estimado en los dos cortes del mismo julio; ni el mejor peso retrospectivo mejora más de **0,0112 clientes/lote** en el diagnóstico sin redondear y con macro oracular. No promover. [Informe](../experiments/ensfinal/c/report.md).

**B · Ensamble por familias.** A igual asignación EBM, la jerarquía acotada obtuvo **123,35 rolling / 179,89 embargo** frente a **122,55 / 179,89** del principal y **123,12 / 179,89** de la mediana plana acotada. Empató tres cortes con el principal y perdió junio y agosto rolling. El cap igualó las dos reglas de ensamble en cuatro cortes. No se ajustaron pesos OOT: solo un pseudo-destino admisible fuera de julio para rolling y ninguno en embargo. No promover. [Informe](../experiments/ensfinal/b/README.md).

**E · Desacuerdo entre scorers.** Atenuar logits EBM según desacuerdo de rango con v7, conservando la macro, cambió el MAE14 entero en **+0,00483 rolling / −0,00390 embargo / −0,00363 normal** frente al principal. El placebo por tramos de riesgo obtuvo mejor MAE normal y el log-loss individual del candidato empeoró los cinco cortes. A macro oracular solo agosto rolling supera a ambos comparadores. No promover. [Informe](../experiments/ensfinal/e/REPORT.md).

**A · Mezcla predictiva exacta.** La mediana de la mezcla Poisson-binomial preferente al principal obtuvo **123,27 rolling / 181,86 embargo / 16,60 normal**. El promedio de probabilidades con los mismos pesos y redondeo obtuvo **123,25 / 181,81 / 16,61**: la distribución aporta solo **0,01** de mejora normal frente al promedio, y pierde rolling y embargo. Los pesos iguales por familia, solo como sensibilidad, empeoran a **123,68 / 182,65**. No asignar probabilidades de régimen ni promover. [Resultados](../experiments/ensfinal/a/results.md).

**Decisión · 17:11 Lima.** Cinco líneas completadas; ninguna justifica CSV nuevo. El principal conserva **122,55 / 179,89 / 16,75** de MAE14 histórico. Mantener v6 para cobertura de composición y baja demanda; si se incorpora manualmente el segmentado ya reproducido, sustituye solo a v7. No se infiere la selección privada ni se accede a septiembre para este análisis.
