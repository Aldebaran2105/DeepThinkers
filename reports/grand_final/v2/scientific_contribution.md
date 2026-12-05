# Contribución científica aplicada

No reclamamos invención de RFF, EBM, cuantificación ni newsvendor. La aportación defendible es **diseñar y falsar una regla explícita que limita adaptación macro multifuente antes de reconciliar micro**, y distinguir esa evidencia del valor de la decisión posterior. El experimento empresarial es factorial: comparar política bajo mismo pronóstico y comparar pronóstico bajo misma política.

## Algoritmo principal congelado

```text
Con historia permitida: ajustar diseño, ancla v7, EBM y rasgos RFF.
Por periodo t y clase y, almacenar μ[t,y] = media de φ(X) condicionada.
Con destino: validar esquema; obtener peso de guardia w y ancla a.
Si w = 0: devolver ancla uniforme, sin composición accionable.
Para cada t, proyectar media destino sobre el segmento μ[t,0]–μ[t,1].
r = a + w clip(0.25 × (mediana(r_t) − a), −0.003, 0.003).
Reconciliar EBM a r con guardia; agregar por lote fuera del predictor.
```

Para `N` filas, `D` rasgos RFF y `d` variables por vista, la transformación densa cuesta `O(NdD)` y la referencia ocupa `O(TD)` con T meses; la versión actual puede materializar matrices de rasgos, no usa matriz kernel `N×N`. Proyectar todas las referencias cuesta `O(TD)`; EBM suma búsquedas por término, reconciliar con I iteraciones cuesta `O(IN)` y agregar `O(N+L)` más ordenación de restos `O(L log L)`. Ajuste del scorer tiene costos adicionales, no son cotas de entrenamiento EBM.

| Literatura | Diferencia verificable |
|---|---|
| [Zhang et al., 2015](https://doi.org/10.1609/aaai.v29i1.9542) | No aprende una mezcla fuente causal ni pesos libres: proyecta por fuente y limita el delta. |
| [Rahimi y Recht, 2007](https://papers.nips.cc/paper_files/paper/2007/hash/013a006f03dbc5392effeb8f18fda7555-Abstract.html) | Usa RFF existentes para momentos condicionados, no propone un kernel nuevo. |
| [Alexandari et al., 2020](https://proceedings.mlr.press/v119/alexandari20a.html) | ML bajo label shift es baseline científico; nuestro cap no presupone que se cumpla label shift ni calibra un posterior. |
| [Elmachtoub y Grigas](https://doi.org/10.1287/mnsc.2020.3922) | Evaluamos costo aguas abajo; no entrenamos con una pérdida decision-focused. |

**Ablaciones que sí se defienden:** v7 126,07 vs EBM+cap 122,80 rolling; RFF directo 112,90 rolling pero 21,85 normal y hasta +1 898,36 por lote en estrés composición frente a v7. Oráculo EBM 17,74 vs logística 17,89, solo diagnóstico. No sumar diferencias como identidad causal. Las nuevas densidades y cruces se evalúan como sustituciones, no sumadas a estos efectos.

**Fallo y transferencia:** la deriva paralela a `μ1−μ0` imita cambio de tasa; la mediana no protege de sesgo común y el cap limita magnitud, no error. Aplicable como hipótesis a otros conteos si existen referencias por clase, predictores legítimos, objetivo agregado y pruebas de drift; se requiere calibrar/validar guardias de nuevo, no trasladar los límites numéricos como universales.
