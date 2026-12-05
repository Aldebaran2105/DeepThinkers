# Programa competitivo final · Data League 2026

## Protocolo y separación de decisiones

Se conservan cinco folds (rolling junio–agosto y embargo julio–agosto), pseudo-lotes y diez semillas históricas. Macro y composición se evalúan por separado. La simulación diagnóstica usa otras 128 semillas compartidas por escenario, 20 lotes balanceados y redondeo coherente. No agrega cortes ni estima probabilidad de ganar. No se reconstruyen los seis lotes del ranking público ni se usa el leaderboard. La selección se congela antes de leer X oficial.

### Qué se compara

- **Mediana por fuente:** con una sola transformación robusta por fold, construir centroides RFF por clase en cada mes y resolver la mezcla binaria separadamente. No se excluye julio. La corrección toma 25 % del delta frente a macro v7, cap simétrico ±0,30 pp, guardia de calidad y reconciliación. EBM cambia solo la composición. Estos parámetros proceden de la ronda multisource; no de un barrido sobre la cartera oficial.
- **Corrección relativa (hipótesis nueva):** mediana de `r_DFM,t−r_transportado,t`, en vez de mediana de tasas menos un único nivel global. Ambas coinciden si las anclas de cada mes son el mismo escalar, igual al nivel global. La ancla de cada mes se transporta con el scorer v7 y límite previo de 0,5 pp. Una tasa fuente históricamente alta no se toma automáticamente como evidencia de exceso de demanda.
- **Fiabilidad por exclusión (hipótesis nueva):** `I=max_t |mediana(r sin t)−mediana(r)|`; se reduce peso y cap por `1/(1+I/0,03)`. En un solo dominio no puede estimarse sensibilidad que distinga fuentes, y el brazo coincide con el cap de referencia. Un sesgo compartido podría anular el diagnóstico.
- **Auditoría del estrés:** el generador histórico da peso 3 a las probabilidades del tramo superior del 30 %, y 1 al resto, con remuestreo con reemplazo de tamaño N. La masa esperada del tramo superior pasa de 30 % a 56,25 %. Es un desplazamiento de composición deliberadamente fuerte, no la repetición de un cliente identificable ni una hipótesis económica confirmada.

### Cota de precisión macro y significado de las simulaciones

Para los **20 lotes oficiales completos** y N=68 248, `MAE≥N|Δr|/20`. MAE menor a 10 / 15 / 16,166666 / 20 / 25 requiere error macro menor que **0,293 / 0,440 / 0,474 / 0,586 / 0,733 pp**, respectivamente. Son condiciones necesarias, no suficientes: hay dispersión micro aun si la cota es cero. Las curvas `oracle_offset` fuerzan un error conocido, positivo o negativo, exclusivamente para medir el costo de un nivel impreciso. Las simulaciones `level` comparten realizaciones dentro de cada cartera y no estiman frecuencia real de shock. El Pareto compara normal, julio, embargo y oráculo; conserva peor nivel, regret y frecuencia de scores bajos cuando están medidos, sin imputarlos a otros brazos.

## Literatura

- [Zhang, Gong y Schölkopf, AAAI 2015](https://doi.org/10.1609/aaai.v29i1.9542): combinación de referencias en adaptación multifuente. La parametrización convexa por masas `q[t,y]` evita un producto de tasa y peso, pero no vuelve identificable el total positivo por sí sola.
- [Zhang et al., ICML 2013](https://proceedings.mlr.press/v28/zhang13d.html): el cambio condicional se puede modelar imponiendo restricciones a transformaciones; esas restricciones no se certifican causalmente en este dataset.
- [Shui et al., ICML 2021](https://proceedings.mlr.press/v139/shui21a.html): relevancia de similitud condicionada, no equivalencia marginal. El control por exclusión de esta ronda no es una implementación de su algoritmo.
- [Redko et al., AISTATS 2019](https://proceedings.mlr.press/v89/redko19a.html): transporte y proporción de clase conjunta. El contraste eficiente opera sobre prototipos; transferibilidad depende de la geometría y el supuesto de shift.

Un cambio arbitrario de `P(Y|X)` con X fija no puede distinguirse mediante recuentos, transporte, kernels ni robustez doble. Los candidatos son decisiones operativas bajo supuestos, no identificaciones causales del régimen futuro.

## Resultados y falsación

**Mezclas específicas por clase.** El QP asigna masas no negativas con suma uno; penaliza el desvío de los pesos comunes dentro de cada clase. La variante RFF con λ=0,1 quedó en **145,69 rolling / 163,08 embargo**. El beneficio en embargo no se sostuvo rolling, y robustificar solo los negativos no cambió el resultado RFF con la regla ensayada. El control sintético sí mejoró con un negativo contaminado, pero no resuelve la deriva paralela de residuo cero. Se conservan 31 configuraciones × 5 folds y diagnósticos en `experiments/final_competitive_research/convex/`.

**JCPOT.** La adaptación al transporte entre prototipos ponderados convergió en cinco folds. Dio **98,07 de MAE en julio**, pero sobreestimó junio (**29,73 %**) y agosto (**31,99 %**). Terminó en **308,61 rolling / 233,13 embargo**. El cap recuperó **123,82 / 179,61**, sin ventaja sobre RFF acotado. No se promueve el estimador directo ni se usa el cap para vender un tercer mecanismo que en los folds satura hacia la misma decisión.

**Transporte doblemente robusto.** Cinco particiones internas de cross-fitting por fold. DR con density ratio obtuvo **148,39 rolling / 188,74 embargo**; el balance entrópico sin corrección obtuvo **148,27 / 189,30**. El desequilibrio de covariables cae, pero julio sigue alrededor de **18,36 %** frente a **28,40 %** real. La doble robustez bajo covariate shift no sustituye la hipótesis de transporte del resultado. Ver `experiments/final_competitive_research/dr/`.

**Qué disparó RFF.** En el estrés de agosto, la etiqueta remuestreada subió de **19,36 % a 24,96 %**, pero las tres tasas fuente dieron **82,32 / 89,54 / 85,72 %**. La calidad quedó en **1**, no hubo saturación al recortar P a [0,1], y la separación de clases fue **0,349–0,425** en norma RFF: no era un denominador degenerado. Al proyectar el desplazamiento respecto del centroide negativo de julio, el bloque tarjeta aporta **55,49 pp** y RCC **25,08 pp** a la tasa bruta de **85,72 %**; no son efectos causales ni incrementos respecto del fold limpio. El remuestreo alteró X dentro de cada clase. La influencia entre fuentes no detecta por sí sola ese sesgo compartido. La corrección acotada pasó de **19,61 % a 19,91 %** sobre esa misma cartera perturbada, en vez del **85,72 %** directo. Esto limita el daño, no identifica la magnitud del cambio real.

**Nuevas correcciones.** La mediana de residuos respecto de niveles mensuales transportados dio **123,20 rolling / 179,61 embargo / 17,90 normal**. Atenuar por influencia dio **122,85 / 179,87 / 17,10**. Esta última casi conserva el rendimiento normal, pero no supera a la acotada base en rolling/embargo ni elimina sesgo común. Se conserva como contraste y no como archivo que añade una versión más de la misma corrección.

**Integración micro.** A macro v7 fija se reprodujo atención y se compararon mezclas de probabilidades, logits y 75:25 a favor de EBM, sin pesos aprendidos del destino. El promedio de logits tuvo el menor oráculo rolling (**17,63**); la mezcla 75:25 dio **126,010 rolling / 188,995 embargo**, frente a **126,013 / 188,986** de EBM. Esta mejora micro no compensa el coste de un segundo scorer en la entrega. EBM solo fue la opción más simple probada con la corrección macro principal.

**Decisión competitiva.** En las 256 particiones de los dos meses normales en conjunto (128 por mes, 20 lotes por partición), **43,36 % de las particiones** para EBM a tasa v7 quedaron por debajo de 16,166666, frente a **42,58 %** para v7 y **39,45 %** para EBM + cap. El integrado gana en el compromiso histórico que incluye julio y embargo, no en frecuencia de umbral bajo condicionada a meses normales. Ante los cinco niveles simulados, su peor regret promediado por nivel fue **18,42**, frente a **23,70** de v7 y **17,03** de la corrección relativa. En normales con tasa oracular, EBM suma aproximadamente **16,88** de MAE medio; al imponer un error de +0,3 pp sube a **18,81**, y a +0,5 pp a **22,04**. No son probabilidades de desempeño oficial.

## Reproducción de entrega

En Windows, desde la raíz, con las dependencias previas y `interpret-core==0.7.6` en `artifacts/acceleration/deps-ebm`, usar `PYTHONPATH=src OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2` y el Python de `.venv-tadq`. Usar rutas nuevas:

```bash
python scripts/final_portfolio.py --out experiments/final_competitive_research/replica-historica
python scripts/final_portfolio.py --selection configs/final_competitive_research/delivery_selection.json --out artifacts/final_competitive_research/replica-entrega
python -m pytest tests -q
```

El runner comprueba las huellas congeladas antes de leer la cartera oficial. Dos entrenamientos separados reprodujeron el mismo CSV byte a byte, además de recarga del modelo, invariancia a reversión de filas y validación frente a plantilla y mapa oficiales. Los [manifiestos](../../artifacts/final_competitive_research/) registran insumos y hashes. Solo los dos CSV recomendados están en la carpeta de carga. No se envió ninguno.

**Alcance:** se reutilizaron KDEy por fuente, segmentación por tarjeta, regiones convexas de compatibilidad y medianas de mezcla de la ronda anterior como controles o antecedentes. No se implementaron en esta ronda un nuevo KDEy con pesos libres por clase, barycenters Wasserstein, calibración beta/isotónica OOT ni un boosting residual OOT. Los resultados de prototipos no agotan JCPOT ni validan transformaciones financieras location-scale. Las comparaciones de esta ronda siguen siendo retrospectivas, incluso cuando reproducen el mismo signo en dos protocolos.

[Tabla maestra](../../experiments/final_competitive_research/experiment_master.csv) · [Métricas por fold](../../experiments/final_competitive_research/fold_metrics.csv) · [Distribución de MAE](../../experiments/final_competitive_research/competitive_score_distribution.csv) · [Pareto](../../experiments/final_competitive_research/pareto_candidates.csv) · [Regiones de decisión](../../experiments/final_competitive_research/decision_regions.csv)
