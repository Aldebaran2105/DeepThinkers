# Revolution-Lite · experimento de identificación, no modelo de entrega

GMM diagonal regularizado de seis estados en cinco atributos financieros transformados con el diseño histórico (winsor, transformaciones configuradas e imputación). Hasta 12 000 filas de ajuste, dos inicializaciones con semilla fija. El modelo asigna un estado duro; el GMM es una partición, **no** una densidad fiel para masas en cero ni una interpretación de estados económicos. Se estiman frecuencias suavizadas por clase, pooled y promedio mensual; la marginal destino se ajusta en grilla 0,5 pp. No se usan etiquetas destino para inferir. La ablación `latent_no_adapt` usa mediana histórica y EBM, no una arquitectura jerárquica; `latent_state_micro` reemplaza EBM por el posterior de estado a macro común.

| Variante | MAE rolling | MAE embargo |
|---|---:|---:|
| EBM + cap | 122,80 | 179,63 |
| Latente: pooled | 145,76 | 170,79 |
| Latente: pesos mensuales iguales | 151,47 | 170,79 |
| Latente: estados también en micro | 151,47 | 171,12 |
| Mediana histórica a micro EBM | 135,68 | 195,88 |

El número menor de embargo no compensa los errores rolling de junio/agosto. El agrupamiento no recuperó señal fiable de demanda; no continuar a Joint/Hierarchical/Deep sin nuevo supuesto validable. No se compararon priors ni estabilidad de correspondencia de estados entre inicializaciones; el perfil marginal no sustituye esas pruebas.

## Perfil y falsación

Para tasa `r`, mezcla `m_r=(1−r)f_0+rf_1`. Bajo contaminación `e`, `q=(1−e)m_r+eh` con `h` distribución libre. Maximizar multinomial equivale a encontrar `q_j=max((1−e)m_{r,j},a·obs_j)` con suma 1. La devianza reportada es `2 KL(obs||q)` por fila; se perfila **un supuesto**, no se calibra cobertura. Rolling agosto, promedio mensual: 18 % / 28 % dan devianzas por fila 0,000968 / 0,001372 si `e=0`; ambas son numéricamente cero si `e=0,15`. Eso no demuestra que e=0,15 sea real ni que la tasa sea alguna de las dos.

En 14 mundos/pasos sintéticos sin error muestral, el fit recupera label shift puro y shocks visibles bajo su propio supuesto, pero entrega 38,5 % ante covariate shift con 24,07 % verdaderos. Para cambio condicional de 5 %, la tasa 20 % se recupera cuando se concede la contaminación correcta; con 15 % de flexibilidad, la región exacta en grilla es 6–40 %. Dos mundos con X idéntica y prevalencias 18 % y 28 % producen exactamente la misma inferencia. Escenarios persistente y transitorio son comparaciones de snapshots, no un modelo de transición.

## Referencias y siguiente experimento

| Fuente | Supuesto y prueba aplicable |
|---|---|
| [Katz-Samuels et al.](https://jmlr.org/papers/v20/17-576.html) | Identificación de mezclas bajo condiciones suficientes; no aplicar garantías al crédito. Probar si la región se abre al relajar base fija, como en este perfil. |
| [Lipton et al.](https://proceedings.mlr.press/v80/lipton18a.html) | Label shift e invertibilidad; el contraste mínimo exige separación y validación por clase, no solo densidad marginal. Este runner no es BBSE. |
| [Zhang et al.](https://doi.org/10.1609/aaai.v29i1.9542), [Redko et al.](https://proceedings.mlr.press/v89/redko19a.html) | Mezclas multifuente y transporte: reutilizar los controles QP y JCPOT históricos, no atribuir mejora causal. |

No se implementó CPSM nuevo, inferencia bayesiana ni estimación generativo-discriminativa conjunta. Siguiente experimento si hay corte autorizado: medir estabilidad de `P(Z|Y)` contra la del scorer, con perfiles restringidos por validación previa; solo avanzar si reduce sensibilidad y MAE fuera de los cuatro meses usados. [Perfiles y ablaciones](../../experiments/grand_final/research-v2/) · [Controles](../../experiments/grand_final/synthetic_controls.csv).
