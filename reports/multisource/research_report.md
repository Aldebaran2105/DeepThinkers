# Cuantificación robusta con múltiples fuentes

## Diseño y contraste causal limitado

Se conservaron tres folds rolling, dos con embargo, diez semillas y 20 pseudo-lotes. Solo se ajustaron mapas de entrenamiento histórico. No hubo acceso a septiembre ni a Kaggle. El contraste que identifica el **efecto del algoritmo de pooling**, no una causa económica, mantiene la representación y la X destino fijas y cambia únicamente cómo se combinan las referencias. Las etiquetas destino se usan después para medir error y descomponer deriva; no alimentan las tasas. Un control de consistencia compara el MAE v7 con la referencia anterior a `1e−8`.

Para clase `y`, pooling por registros da a cada mes `n[t,y]/Σ_t n[t,y]`. El balance por clase usa un vector común, uniforme o proporcional al número de filas del mes. La mediana de cuantificaciones mensuales no es la cuantificación de los centroides medianos: la primera agrega tasas después de normalizar por la separación de cada fuente. Se probaron ambos, pesos Huber alrededor de un medoide conjunto de las dos clases y un peso de precisión aproximado basado en separación y tamaños por clase. No se ajustaron múltiples redes para este contraste: se usaron cinco vistas financieras, su RFF concatenado, ocupación dispersa de hojas y un histograma de score logístico. Los dos últimos emplean una reserva de 30 % histórica, disjunta del ajuste del mapa. El control KDE ajustó una mezcla de densidades suavizadas sobre el mismo score retenido en cada fold, cambiando solo las referencias. No es réplica exacta del cross-fit KDE de aceleración.

## Hallazgo: el rebote no se explica solo por el peso extra de julio entre positivos

En agosto rolling, julio representa **44,09 % de los positivos y 30,65 % de los negativos** de la referencia, frente a 33,33 % en un promedio uniforme. A pesar de ello, igualar los pesos **aumenta** la estimación RFF de **22,59 % a 22,90 %**, frente al **19,36 %** real. La dirección discriminativa apenas gira (coseno **0,99997**). Al retirar julio sin cambiar el mapa, la tasa baja a **19,85 %**; retirando solo sus negativos, a **19,62 %**; retirando solo sus positivos, sube a **22,81 %**. Eso falsifica que el peso extra de julio entre positivos explique por sí solo el rebote RFF. No autoriza eliminar julio como regla.

En retrospectiva, con `δ = m_destino − [(1−r_real)μ₀+r_real μ₁]`, el sesgo de proyección bruto es `δᵀd / ||d||²`, `d=μ₁−μ₀`. En agosto rolling, **3,223 pp** proceden de la discrepancia negativa ponderada y **0,001 pp** de la positiva con esta representación. Es una descomposición algebraica con etiquetas destino; no determina qué originó la deriva. El mismo retiro de julio deja **21,77 %** en referencia logit, **22,67 %** en hojas y **30,33 %** en amortización, de modo que el mecanismo no es universal.

La mediana de tasas fuente RFF reduce agosto a **20,03 %**, MAE **26,54** frente a **110,47** del pool. En los tres cortes rolling reduce la media de **140,53 a 112,90**, y embargo cambia poco (**161,66→161,39**). Su agosto aún pierde frente a v7 (**17,11**); el efecto en julio es casi nulo frente al pool (**293,93→295,00**). La mediana por coordenada logra **113,59 rolling**. Las referencias robustas que solo atenúan pesos pueden ser inactivas: en RFF, el radio Huber elegido reproduce el promedio común. KDE replica el efecto local: mediana por fuente baja agosto de **21,36 % a 19,30 %**, pero da **15,40 %** en junio y **17,93 %** en julio; no es mejora macro general. No confundir este KDE con el rango **23,22–25,27 %** de los nueve cuantificadores de aceleración, que usaban otra construcción de score/referencia compartida.

## Separar prevalencia de deriva

En ridge se perfiló `min_β ||m−μ₀−rd−Uβ||²+λ||β||²`. `U` usa desvíos mensuales de los momentos de clase, compartidos entre clases o con bases separadas escaladas por `(1−r,r)`. La penalización es 0,1 o 1 veces la norma espectral al cuadrado, sin ajuste con destino. La rama compartida reduce a una distancia anisótropa; la específica se explora en una rejilla de tasas con refinamiento local. En RFF, las cuatro variantes dan **145,85–173,16 rolling**: permitir deriva no evita que el término interceptado absorba parte de la señal de clase.

**Hipótesis propia:** representar cada clase como combinación convexa de sus centroides históricos, sin exigir pesos idénticos entre clases. Con masas `a[t,y]≥0`, suma uno y `r=Σ_t a[t,1]`, minimizar discrepancia `L∞` y luego maximizar/minimizar `r` con tolerancia adicional del 5 % de la separación `L∞` de la referencia común. Las cotas son exactas para ese problema lineal, no para la verdadera distribución de Y. En agosto rolling: RFF **15,24–35,38 %**, score **15,20–35,96 %**, hojas **19,01–40,21 %**. Un residuo pequeño no identifica una tasa única. Los controles sintéticos prueban casos sin deriva, ortogonal, parcialmente alineada, paralela, fuera del subespacio, específica por clase y X fija con dos priors compatibles, además de permutación de fuentes.

## Segmentación y decisión

El grupo con tarjeta en agosto rolling ofrece **32,03 %** frente a **32,46 %** observado, pero dispersión entre fuentes de **18,56 pp**, y en julio **29,61 %** frente a **48,07 %**. El grupo sin tarjeta explica una parte importante del rebote de agosto (**23,42 %** frente a **14,00 %**). El ajuste segmentado directo llega a **184,17 rolling**; con shrinkage a tasas segmentadas implícitas de v7, **128,01 rolling / 164,83 embargo**. Esa ventaja en embargo no prueba que el grupo sea una señal adelantada.

El banco de tasas aplica perturbaciones de nivel de **−10, −3, 0, +3, +10 pp**, con uniformes comunes en cada mes y composición v7, además de cambios de calidad/mezcla separados. Régimen neutral, alcista, bajista y simétrico estresado son supuestos externos, **no probabilidades aprendidas**. Regret compara acciones disponibles en cada panel; no confundir peor MAE con peor regret. Se aproxima la distribución de conteos por mezcla de normales condicionales, con desviación de referencia conservada y medias desplazadas por tamaño de lote. Se contrastan media redondeada, reparto coherente, mediana marginal por CDF y minimax discreto entre brazos; no se afirma exactitud Poisson-binomial ni cobertura. La frontera histórica deduplica firmas emparejadas, informa peor panel y regret cuando existen, y no trata faltantes como cero.

## Profundización e integración

La mediana RFF fue el mejor brazo rolling nuevo (**112,90**, −13,17 frente a v7), pero bajo cambio de mezcla llegó a añadir **1 898,36** clientes/lote de MAE en un corte perturbado. La variante acotada toma el **25 % de la diferencia** respecto de v7 y limita la corrección a **±0,30 pp**, antes de aplicar la guardia. Fue una profundización elegida después del screening, no una confirmación con datos nuevos.

| Brazo | Junio | Julio | Agosto | Rolling | Embargo | Normal | Oráculo |
|---|---:|---:|---:|---:|---:|---:|---:|
| v7 | 17,02 | 344,09 | 17,11 | 126,07 | 189,00 | 17,06 | 17,89 |
| RFF 10 % anterior | 17,03 | 339,07 | 19,14 | 125,08 | 184,72 | 18,08 | 17,89 |
| Mediana RFF directa | 17,17 | 295,00 | 26,54 | 112,90 | 161,39 | 21,85 | 17,89 |
| Mediana RFF acotada | 17,04 | 333,81 | 17,61 | 122,82 | 179,61 | 17,33 | 17,89 |
| EBM a tasa v7 | 16,98 | 344,09 | 16,97 | 126,01 | 188,99 | 16,97 | 17,74 |
| EBM + mediana acotada | 16,99 | 333,81 | 17,61 | 122,80 | 179,63 | 17,30 | 17,74 |

El integrado mejora rolling **3,27** y embargo **9,37** frente a v7; su mejora principal proviene de macro, no del EBM. La mediana acotada supera a RFF 10 % en normal, rolling y embargo retrospectivos, pero la corrección sigue chocando con la oposición entre escenarios: bajo X fija reduce MAE medio **5,26** en los shocks positivos y lo aumenta **5,26** en los negativos. El peor deterioro emparejado del integrado fue **10,28**. Cuando la guardia desactiva la adaptación, el respaldo se conserva. El mínimo peor regret de los brazos simulados fue **14,97** (`family_cap`), frente a **18,45** de la mediana cap y **23,71** de v7; este resultado depende del banco y de la definición de escenario. No se identificó un indicador disponible que decida cuándo aplicar el ajuste alcista.

**Recomendación:** conservar v7 para entrega. Mantener la mediana por fuente acotada como candidato experimental para la siguiente validación, por su mejor compromiso histórico y exposición limitada; no usar el resultado de agosto para declarar superioridad prospectiva. La mediana directa no es defendible como pronóstico operativo. No se generó un CSV nuevo. Se completaron **63 brazos × 5 folds**, incluidos controles y ablaciones, con **397,9 s sumados** de ejecución de folds (no incluye análisis ni documentación), **64 pruebas** aprobadas y CSV v6/v7 intactos. Los valores por fold, tiempos, firma de insumos y referencias están en las tres ramas de ejecución.

## Lecturas verificadas

- [Redko et al., AISTATS 2019](https://proceedings.mlr.press/v89/redko19a.html), adaptación multifuente bajo target shift: antecedente, no implementación de JCPOT.
- [Dussap et al., ECML PKDD 2023](https://arxiv.org/abs/2306.04376), DFM y desviaciones de mezcla: un sesgo paralelo puede persistir a pesar de un residuo pequeño.
- [Moreo et al., KDEy](https://doi.org/10.1007/s10994-024-06726-5), mezcla de densidades de score por máxima verosimilitud; aquí rejilla unidimensional y ancho fijo.
- [Gneiting, 2011](https://arxiv.org/abs/0912.0902), acción óptima bajo pérdida absoluta: mediana de la distribución predictiva, no media del régimen.

## Reproducción

Usar el entorno fijado del repositorio, `PYTHONPATH=src` y dos hilos BLAS/OMP. Desde la raíz, con rutas nuevas:

```bash
python scripts/run_multisource.py --out experiments/multisource-replica/screen-v1
python scripts/multisource_density.py --out experiments/multisource-replica/density-v1
python scripts/multisource_deepen.py --out experiments/multisource-replica/deepen-v1
python scripts/summarize_multisource.py --run experiments/multisource-replica/screen-v1 --out experiments/multisource-replica
python -m pytest tests -q
```

El EBM usa la dependencia aislada `interpret-core` de aceleración. Checkpoints agregados y manifiestos de insumos/código en cada rama. No se exportaron predicciones individuales ni CSV de entrega.
