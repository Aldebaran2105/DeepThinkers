# TADQ v8 · Cuantificación condicional: resultado de investigación

**Decisión: conservar v7.** No se encontró un método con mejora defendible sobre **126,07 MAE rolling, J 212,09, 189,00 con embargo y 17,89 oracular**. No se puntuó la cartera oficial con los nuevos modelos, no se generó CSV v8 y no se envió nada a Kaggle. Se conserva el MAE público 29,50 de v6 solo como registro externo; el score de v7 y el privado siguen desconocidos. Todos los meses de evaluación ya eran conocidos.

## H1 — La mezcla condicional puede recuperar un shock, pero aquí no lo identifica con fiabilidad

Se revisó [Teisseyre y Mielniczuk, §2–3, teoremas 1–2](https://arxiv.org/html/2503.02583) y su [código oficial](https://github.com/teisseyrep/CPSM/blob/main/CPSM/cpsm.py): odds de posterior fuente divididas por odds de prevalencia fuente condicional, seguidas de un M-step logístico. Se implementó una **adaptación binaria saturada**, no una réplica del artículo: dos variables Z discretizadas por medianas de entrenamiento y tres A por partición; faltantes son categoría propia. Con tablas suavizadas de `P_src(A_bin|Z_bin,Y)`, los posteriors fuente con y sin A se obtienen por Bayes y frecuencias, de modo que el cociente de odds es el cociente de densidades de clase. Con un indicador por estrato Z, el M-step logístico es exactamente la media de los posteriors del estrato. Se compararon tres inicios (0,1/0,5/0,9; 500 iteraciones) con maximización directa de una mezcla convexa en la tasa para separar convergencia lenta de falta de información. La predicción reportada usa el máximo directo y el posterior correspondiente. No se entrenó un CPSM continuo ni se tomaron etiquetas objetivo para elegir anclas, calibrar o adaptar la tasa.

**Controles sintéticos.** Con CPS válido, la tasa estimada fue **28,36 %** vs **28,19 %** real en el shock, y **20,62 %** vs **20,29 %** sin cambio global esperado. Con label shift convencional, **28,36 %** vs **28,13 %**. Los comparadores EM marginal/PACC/HDy coinciden casi exactamente en el caso Bernoulli de un único momento y no constituyen tres fuentes de información. En el caso con media fija se recuperaron cambios por Z (ver JSON), no una ventaja global sobre los comparadores. Violaciones aditivas de 0,02 y 0,07 en probabilidad del ancla dieron **31,40 %** y **39,04 %** con tasa real **28,19 %**. Con ancla débil, **34,95 %**; con ~50 % de soporte ausente, el fallback del prototipo deja **18,93 %**. Dos mundos con los mismos X devolvieron exactamente **20,38 %**, con etiquetas de **12,14 % y 28,24 %**. El ancla histórica sintética de 20 % no es un v7 entrenado en esos mundos. [Controles](../experiments/v8/screen-v1/synthetic.json).

| Modelo | Jun | Jul | Ago | Media rolling | J | Embargo | Oráculo |
|---|---:|---:|---:|---:|---:|---:|---:|
| v6 (caché) | 16,99 | 343,99 | 32,95 | 131,31 | 217,31 | 188,47 | 18,00 |
| **v7** | 17,02 | 344,09 | 17,11 | **126,07** | **212,09** | 189,00 | **17,89** |
| CPS ENT condicionado a RCC | 139,13 | 61,73 | 663,57 | 288,14 | 454,04 | 375,53 | 19,36 |
| CPS RCC condicionado a ENT | 31,40 | 300,64 | 92,58 | 141,54 | 216,70 | 168,99 | 18,72 |
| Cloglog, misma macro v7 | 17,01 | 344,09 | 17,18 | 126,10 | 212,12 | 189,01 | 17,92 |
| Cloglog, transporte propio | 17,11 | 345,74 | 17,42 | 126,76 | 213,20 | 190,62 | 17,92 |
| Theil–Sen amortiguado | 17,18 | 349,98 | 17,52 | 128,23 | 215,72 | 195,90 | 17,89 |
| Student-t, escala 0,15 | 16,99 | 348,72 | 20,33 | 128,68 | 215,86 | 193,67 | 17,89 |

**Julio sin etiqueta del objetivo:** ENT condicionado a RCC lleva 18,36 % (v7) a **30,20 %** al adaptar y a **24,49 %** en embargo; la etiqueta real es 28,40 %. Reduce el error absoluto en **8,25 pp** rolling y **6,13 pp** en embargo. No generaliza dentro de los cortes disponibles: junio **14,16 %**, agosto **38,73 %**. RCC condicionado a ENT mejora la media de embargo pero pierde en rolling; no hay justificación para seleccionar el protocolo favorable. El detector balanceado retenido sobre anclas discretizadas obtuvo AUC **0,485–0,522**; el resultado cercano al azar no demuestra invariancia. En julio, ENT tiene TV entre clases de **0,064** ponderada y cambios condicionados por clase de **0,014 / 0,025**: esas desviaciones son apreciables frente a la señal de clase. La dispersión ponderada de EM a 500 iteraciones es **0,159** en tasa de estrato en julio; también se guardaron singular mínimo, curvatura y pérdidas perfiladas a 18/20/28 %. Soporte de estratos categorizados casi completo no garantiza soporte fino en X continua. No se ejecutó una batería adicional de KS/Wasserstein sobre cada variable continua: este screening refuta la utilidad de las dos representaciones probadas, no la existencia de cualquier ancla posible.

## H3 — No hay reconstrucción exacta defendible de ventanas

El [inventario](../experiments/v8/windows-v1/inventory.csv) cubre los 49 renglones del XLSX (47 predictores, fecha y objetivo). No hay pares certificados de sumas/conteos aditivos con ventanas cortas y largas de igual universo. Una desviación no se resta, los conteos de entidades son distintos y los saldos de consumo y convenio no son la misma cartera. Se examinó la posibilidad de inferir medias `SD/CV` y restar sumas de cuadrados corregidas por cambio de media **si** las ventanas fueran completas y el CV usara esos mismos momentos. Para tamaños `m<n`, `SSE_antiguo = SSE_n − SSE_m − m(n−m)/n × (μ_reciente−μ_antiguo)²`. En los cinco cortes disponibles, de mayo a septiembre, resultaron **2,46–3,72 %** SSE negativas con varianza poblacional, y **0,76–2,63 %** con muestral, entre filas con SD y CV válidos. También hubo medias antiguas negativas. Ni la definición de denominador ni el tratamiento de inactividad están verificados; no se truncaron negativos para construir features. Septiembre se leyó solo para este diagnóstico, sin score ni selección.

## H2 — SJS no abre otra fuente identificada

[Chen, Zaharia y Zou, NeurIPS 2022](https://arxiv.org/abs/2209.08436) permiten cambiar `P(Z,Y)` dejando `P(A|Z,Y)` estable. CPS enfatiza el cambio de `P(Y|Z)`, con o sin cambio de `P(Z)`; con Z vacío se recupera label shift. SEES añade el problema de elegir un subconjunto escaso e identificar la mezcla, no soluciona la separación débil ni las violaciones de ancla en el mismo subconjunto. Sin evidencia independiente para otro conjunto, no se implementó SEES. No se afirma imposibilidad para todo SJS.

## H4–H7 — Enlace, tendencia, jerarquía y pérdidas agregadas

- **H4:** BCE cloglog, `p = 1−exp(−exp(η))`, coeficientes compartidos e interceptos temporales libres; sin tiempos de evento ni causas. Se mantienen matriz v7, L2 y control de calidad. A macro v7, la diferencia oracular es **+0,032** clientes. Ni el enlace ni su transporte propio justifican un scorer nuevo. El enlace modela al menos un evento por mes, no demuestra renovación causal ni identifica intensidades separadas.
- **H5:** nivel mediano con 25 % de pendiente Theil–Sen o local, y fallback mediano con menos de tres meses. En historia mayo–julio, las pendientes entre pares van de **0,05 a 10,19 pp/mes**. Theil–Sen mejora a v6 en agosto, pero no supera a v7 ni siquiera en ese mes. La variante de último incremento da **138,43** de media.
- **H6:** cuadratura de ubicación mensual en escala logit, prior `N(logit(0,20),0,75²)`, innovación Student-t con ν=4 y escalas fijas 0,05/0,15/0,35. Un corte cuenta como una observación, sin multiplicar por clientes. El 90 % prior-predictivo se ensancha de **6,8–46,3 %** a **5,5–51,6 %**. En agosto, la mediana posterior predictiva va de **18,37 a 20,82 %**; el intervalo más amplio es **10,28–37,72 %**. Se compararon medianas de tasa usando v7 para asignación, no medianas predictivas exactas de conteo por lote; no hay cobertura temporal validada. No se ejecutaron modelos jerárquicos adicionales sin señal.
- **H7:** `E[(Σe)²]=n² ē²+n(1−n/N)S_e²`; al centrar, solo queda un múltiplo de la varianza residual. Se reutilizó el control de muestreo de v7 y la pérdida Huber agregada previa, sin refit. Pérdida absoluta no es idéntica en general, pero pseudo-lotes no crean regímenes observados. No se entrenó HistNetQ ni una red de bolsas.

## H8 — Identificación parcial y decisión

Para cada estrato se resolvió el mínimo TV entre el histograma objetivo y `(1−r)f0+r f1`; se invirtió la restricción TV ≤ ε por convexidad. Los rangos globales ponderan estratos con su masa objetivo y asignan `[0,1]` a estratos sin soporte; si un estrato contradice la tolerancia, el conjunto conjunto es vacío bajo ese criterio. Son **regiones de compatibilidad**, no intervalos de confianza ni cotas con cobertura. Para ENT condicionado a RCC en julio, ε=0,02 da **4,05–62,05 %** y ε=0,05 **0–90,15 %**. Para RCC condicionado a ENT, ε=0,02 es incompatible y ε=0,05 da **1,10–38,93 %**. La regla de screening (ε=0,02, ancho ≤4 pp, masa sin soporte <1 %) pasó en **0 de 10** combinaciones partición×fold. El fallback coincide con v7. Este gate no detecta cambios condicionales con X idéntica ni se probó como sustituto de la guardia de calidad v7. No se necesita una arquitectura v8 equivalente al fallback.

## Reproducción y control

Desde la raíz, con el entorno existente y `PYTHONPATH=src OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2`:

```bash
python scripts/run_v8.py --out experiments/v8/nueva-corrida
python scripts/audit_v8_windows.py --out experiments/v8/nueva-auditoria
python scripts/summarize_v8.py --run experiments/v8/nueva-corrida --out experiments/v8/nuevo-resumen
python -m pytest -q
```

Screen completo: **96,2 s**, matrices principales ~125–251 MB (no es RSS máximo); cinco checkpoints, fingerprints y versiones en [`screen-v1`](../experiments/v8/screen-v1/). La [tabla maestra](../experiments/v8/experiment_master.csv) y [detalle por fold](../experiments/v8/fold_metrics.csv) separan controles, sesgos, métricas de ranking/calibración, cota agregada y oráculos. Se reprodujeron los cinco MAE v7 a `1e-8`; no se reejecutó LOMO ni un panel operativo completo para candidatos descartados. No hay un holdout temporal fresco, garantía de latencias ni evidencia de score competitivo nuevo.

## Evaluación crítica (0–10)

| Criterio | Nota | Evidencia |
|---|---:|---|
| Rendimiento predictivo | 5 | Ningún candidato mejoró defendiblemente a v7. |
| Estimación macro | 4 | Recuperación parcial puntual, pero falla transferencia. |
| Resolución micro | 5 | Oráculo ≈18; nuevo enlace sin ganancia. |
| Identificabilidad | 3 | Anclas débiles o incompatibilidad bajo pequeñas tolerancias. |
| Generalización demostrada | 2 | Solo meses reutilizados. |
| Robustez | 6 | Se conserva la guardia v7; adaptación condicional sensible. |
| Originalidad aplicada | 7 | Mezcla condicional y regiones de compatibilidad con controles negativos. |
| Fundamentación matemática | 8 | Identidades verificadas y separación explícita de supuestos. |
| Prevención de leakage | 9 | Ajuste en historia, adaptación X y evaluación separadas; no se certifican rezagos. |
| Control de overfitting | 8 | Dos anclas predefinidas, descartes temprano y salida sin promoción. |
| Reproducibilidad | 9 | Configuración, semillas, fingerprints y pruebas. |
| Viabilidad competitiva | 5 | v7 queda disponible; ninguna mejora prospectiva verificada. |
