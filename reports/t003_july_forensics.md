# T003 · Auditoría forense del salto de julio

**Conclusión:** la prevalencia aumenta **10,187 pp** entre los cortes de junio y julio (desembolsos de julio y agosto, respectivamente). Distintos métodos atribuyen a composición observable, en forma simétrica, **0,03–0,19 pp** en esta auditoría. Quedan aproximadamente **10,0 pp no explicados por la mezcla observable**, no atribuibles con estos archivos a una causa económica ni a una alteración del etiquetado. Ningún resultado sobre estos cuatro meses constituye evidencia prospectiva nueva.

## Integridad y cronología

Se reutilizó el contrato de T001: XLSX, esquema, tipos, fecha de fin de mes, dominio binario, cruce de lotes y unicidad de registro. Se recontaron los positivos **12 177 / 12 497 / 19 460 / 13 267**; septiembre carece de `TARGET`. No hay perfiles exactamente duplicados por mes, IDs malformados ni cambios de niveles que documenten un nuevo esquema. Los registros tienen sufijo numérico ordenado; nunca se utilizó como feature. La auditoría encuentra 1 440 / 1 478 / 1 442 filas con algún faltante en junio/julio/agosto; negativos de avance 70/66/72; inversiones de tasas 173/180/172 e inversiones saldo ENT–RCC 34/24/11. Son discordancias de universo o definición por investigar, no evidencia de un error exclusivo de julio.

`precision.csv` conserva dominios, niveles, fracciones de enteros/múltiplos de 0,01 y masa en el máximo. Estas rejillas se miden en valores parseados y no distinguen ceros finales del CSV. El máximo de `ANTIGÜEDAD_SF` avanza 226→230, con 15–16% en el límite: señal de censura o historia disponible móvil, no prueba de extracción defectuosa. Los acumulados de desembolso y ticket requieren confirmar truncamiento, y RCC requiere conocer fecha valor, publicación y revisiones. El CSV no trae eventos, tablas fuente, vintages, inicio/fin efectivo de ventana ni código de etiquetado: no permite verificar deduplicación de desembolsos, rezagos, exposición diferencial o criterios de inclusión. Julio y agosto de 2025 tienen ambos 31 días calendario; no sustenta una explicación por simple longitud del mes. No conocemos ni el calendario operativo de las entidades ni la exposición efectiva del cohort.

## Drift: separar calendario de cartera

| Transición | AUC detector, todas | Sin antigüedad SF | Sin antigüedad SF, tasas máximas y vigencia original |
|---|---:|---:|---:|
| Mayo → junio | 0,708 | 0,582 | 0,524 |
| Junio → julio | 0,703 | 0,583 | 0,526 |
| Julio → agosto | 0,697 | 0,589 | 0,525 |
| Agosto → septiembre | 0,681 | 0,573 | 0,509 |
| Junio → septiembre | 0,760 | 0,663 | 0,607 |
| Julio → septiembre | 0,728 | 0,625 | 0,567 |
| Mayo → septiembre | 0,809 | 0,727 | 0,651 |

LightGBM **solo** para detectar el periodo, con 16 000 filas aleatorias por lado y 35% retenido. No usa fecha, orden, ID ni etiqueta. En junio→julio, permutar `ANTIGÜEDAD_SF` reduce el AUC **0,140**, `MESES_VIG_CREORI_MIN` **0,037**, `TASA_MAXIMA_ACTUAL_ENT` **0,025**. La ablación de tasas y vigencia es conservadora: pueden contener tanto cambio real como información de calendario, no son fugas demostradas. Septiembre es más parecido a **agosto** bajo este detector, luego a julio, y menos a junio/mayo. Las distancias dependen del modelo y del espacio: MMD² reducida en PCA para junio→julio **−0,00040**, julio→agosto **0,00016** y agosto→septiembre ≈0; valores negativos son posibles en el estimador insesgado, no «distancia negativa». PCA robusta ajustada en train del detector, ocho componentes y 600 filas retenidas por lado; no se usó para contrastar igualdad formal. El AUC de cada par no es una métrica simétrica entre distribuciones y no informa sobre la tasa de septiembre.

Tablas `univariate.csv` (KS, PSI, JS, Wasserstein/SD, TV, SMD, cambios de cuantiles y NA), `correlations.csv` (Spearman por pares) y `permutation.csv` en [drift](../experiments/t003/drift/). PSI/JS en bins de referencia con suavizado de 0,5; faltantes en bin separado. Los resultados univariados y multivariados no prueban igualdad de X.

## Anatomía y mecanismos

Los diez deciles fijados con el scorer de mayo suben entre junio y julio: **+2,69 a +19,98 pp**. Los tres deciles superiores aportan **5,47 pp** del aumento global (~54%), los restantes aportan ~4,72 pp. «Generalizado» no significa «uniforme»: la intensidad aumenta con la propensión inicial. Cada dimensión es una partición separada; no sumar aportes entre dimensiones. Se reportan Wilson descriptivo, RR, OR y BH por familia para celdas con ≥300 filas por lado; no prueban independencia temporal ni causalidad. Se usan categorías demográficas solo para análisis; sin reconstrucción de clientes.

| Mecanismo; RMSE segmentado LOSO, deciles | Junio→julio (pp) | Julio→agosto (pp) |
|---|---:|---:|
| Aditivo | 6,94 | 7,27 |
| Multiplicativo | 6,07 | **1,22** |
| Logístico, intercepto | 3,52 | 2,70 |
| Logístico, intercepto y pendiente | **2,76** | 2,83 |
| Complementary log-log | 2,86 | 1,76 |

El ajuste individual parte de un scorer común sin antigüedad SF entrenado en mayo, calibrado en el mes de referencia. Ajusta log loss del mes destino **en los otros segmentos** y evalúa el excluido. No es el contraste T002 de ajustar tasas agregadas ni un backtest predictivo. Por eso no contradice que el multiplicador ganara el contraste T002. En deciles junio→julio, el logístico con pendiente obtuvo Brier **0,17713** y log loss **0,53268**; el cloglog **0,17725 / 0,53272**. Ninguno tiene ventaja transferible probada; con shrinkage y **etiquetas del mismo perfil en otra mitad de julio**, el RMSE decil baja a 0,24 pp, pero es una tarea más fácil, no se compara como LOSO ni se lleva a producción. El reporte [de mecanismos](../experiments/t003/links/links.csv) conserva intercepto, pendiente, Brier, log loss y auxiliares, con residuales por tramo. [Heatmap](../experiments/t003/outcomes/deciles.png) · [Contrastes](../experiments/t003/outcomes/contrasts.csv).

## Descomposición

`μ_ab` = predicción media con comportamiento del mes `a` en la población `b`; 0=junio, 1=julio. Los modelos de resultado se ajustaron por mes y se evaluaron por cross-fitting aleatorio dentro de los dominios retrospectivos. Ese uso de `Y` en julio **es explicativo**, no autorización para predecir julio. Las cantidades contrafactuales requieren estabilidad de las mediciones y soporte; no identifican mecanismos económicos.

| Método | μ00 % | μ01 % | μ10 % | μ11 % | Composición simétrica (pp) |
|---|---:|---:|---:|---:|---:|
| Scorer fijo, diagonales observadas | 18,211 | 18,354 | 28,256 | 28,398 | +0,143 |
| Modelos de resultado, cross-fit | 18,222 | 18,323 | 28,203 | 28,399 | +0,148 |
| Density ratios, cap 3 | 18,211 | 18,181 | 27,985 | 28,398 | +0,191 |
| Celdas comparables de decil | 18,211 | 18,359 | 28,171 | 28,398 | +0,188 |
| Celdas tarjeta × deuda | 18,212 | 18,235 | 28,355 | 28,399 | +0,034 |

Con junio como referencia, g-computation da **+0,101 pp composición, +9,981 pp condicional, +0,095 pp interacción y +0,011 pp residual**. Si se usa julio como referencia, composición es +0,196 pp. Con density ratio cap 3, las referencias de junio y julio dan −0,030 y +0,413 pp, respectivamente. Aun con esa sensibilidad, el orden de magnitud es muy inferior a +10,187 pp. Los ESS ponderados son **63 884 / 64 024**, comparados con 68 622 / 68 525 originales. Recortar scores de dominio a [0,10;0,90] retiene 99,84%; [0,25;0,75], 95,66%. El residual aritmético pequeño no significa que se haya descubierto la causa: **el término condicional usa las etiquetas de julio**. [Waterfall](../experiments/t003/outcomes/waterfall.png) · [Descomposición y sensibilidad](../experiments/t003/outcomes/decomposition.csv).

## Contexto económico separado del modelo

Se descargaron dos series públicas BCRP, **diciembre 2010–septiembre 2025**, sin incluir octubre: [PN00533MM, saldo crédito consumo](https://estadisticas.bcrp.gob.pe/estadisticas/series/mensuales/resultados/PN00533MM/html), millones de soles; [PN07846NM, TEA consumo bancario MN hasta 360 días](https://estadisticas.bcrp.gob.pe/estadisticas/series/mensuales/resultados/PN07846NM). Con variaciones mensuales 2011–2024, medianas julio/agosto/septiembre **−0,109% / +0,987% / +0,882%**. Tras restar la mediana de cada año, el índice estacional robusto de agosto es **+0,028 pp**: no excepcional frente al mes típico. Frecuencia de agosto fuera de 3 MAD escaladas, tras ajuste por mes/año: **0/14** en esta serie de saldos. En 2025, agosto: **+0,841% m/m, +6,095% a/a**, TEA 57,764 frente a 58,031 en julio. Spearman histórico de cambio de TEA rezagado dos meses con crecimiento mensual del saldo **−0,0043**; contraste descriptivo en vintage actual, no prueba ex ante. Un saldo neto mezcla desembolsos, pagos, castigos y otros movimientos; no equivale ni a montos nuevos ni a personas con al menos un crédito.

| Fuente verificada | Cobertura / publicación | Uso y limitación |
|---|---|---|
| [BCRP, resumen semanal 25/09/2025](https://www.bcrp.gob.pe/docs/Publicaciones/Nota-Semanal/2025/resumen-informativo-2025-09-25.pdf) | Agosto, edición de 25 de septiembre | Liquidez del sector privado +5,8% a/a; no solo hogares, y no estaba publicada en julio. El API provee series revisables, sin vintage histórico certificado en esta corrida. |
| [SBS consumo según situación](https://www.sbs.gob.pe/app/stats_net/stats/EstadisticaSistemaFinancieroResultados.aspx?c=E-5203), [boletín banca múltiple](https://www.sbs.gob.pe/app/stats_net/stats/estadisticaboletinestadistico.aspx?p=1) | Tabulados mensuales; disponibilidad inicial no acreditada para cada fichero | Cartera/deudores, no serie demostrada de **personas con nuevo desembolso** alineada con TARGET. No se encontró una serie pública homologable en las fuentes consultadas. |
| [INEI, Producción Nacional](https://www.gob.pe/institucion/inei/informes-publicaciones/7289420-informe-tecnico-produccion-nacional-n-10-octubre-2025) | Agosto 2025, publicada 15/10/2025 | Producción +3,18% a/a; no disponible en julio para anticipar agosto. |
| [SUNAFIL, calendario laboral](https://aplicativosweb6.sunafil.gob.pe/si.calculadoraLaboral/), [feriado 6 de agosto](https://www.gob.pe/institucion/sunafil/noticias/1221941-si-trabajo-este-feriado-6-de-agosto-pero-descansare-en-dias-posteriores-me-correspondera-pago-adicional) | Gratificación julio/diciembre; CTS mayo/noviembre; descanso nacional 6 de agosto | Posibles mecanismos de liquidez o disponibilidad operativa, no atribución causal. No se observaron campañas, canal de venta ni exposición efectiva. |

No se incorporan estas series al modelo. No se calculan índices estacionales de un supuesto flujo de nuevos clientes porque no se acreditó una fuente equivalente. [Series descargadas y cálculos](../experiments/t003/macro/).

## Señales y pruebas predictivas

El [ranking](../experiments/t003/summary/signal_ranking.csv) ordena asociación individual por el promedio absoluto de Spearman de junio y agosto, **no** capacidad de anticipar un nuevo mes. Las tres primeras: monto usado de tarjeta RCC (**0,220**), número de entidades donde usa tarjeta (**0,216**) y entidades con deuda de consumo 3M (**0,215**). La masa por encima del p95 de mayo del uso de tarjeta apenas cambió, **4,93% → 5,01%**, aunque la asociación con `TARGET` creció en julio. Para entidades de consumo 3M, la cola pasa de **1,78% a 1,82%**. El riesgo principal es el rezago RCC y el universo de deuda/uso; no se puede convertir esos montos en utilización de línea o en crédito nuevo.

Se contrastaron siete señales juntas, no mediante búsqueda: volatilidad de saldo ENT 6M/24M, concentración CMAC actual menos 3M, máximo de meses pendientes ≤3, saldo RCC/ingreso, uso de tarjeta/saldo RCC, avance × uso de tarjeta y desembolsos 60M/meses activos 60M. Son proxies de composición a la fecha de corte; un máximo ≤3 no identifica cualquier crédito por vencer, y el último cociente solo es intensidad comparable si las dos ventanas efectivas coinciden. Denominadores no positivos se tratan como faltantes. Ver [inventario por familias de T002](t002.md#h5--auditoría-de-señales-adelantadas) y tablas T003 de colas, precisión y correlaciones. Se midió el **aporte conjunto**; no se atribuye incremento individual de MAE a cada derivada.

| Método PCC, sin techo de antigüedad | Jun rolling | Jul rolling | Ago rolling | Jul embargo | Ago embargo |
|---|---:|---:|---:|---:|---:|
| Logística base | 17,06 | 344,76 | 84,05 | 343,97 | 34,49 |
| Logística + señales | 17,06 | 344,87 | 83,74 | 344,19 | 34,59 |
| Árboles de baja complejidad | 17,28 | 343,95 | 86,35 | 344,10 | 32,26 |
| Árboles + señales | 17,21 | 344,01 | 86,56 | 344,47 | 32,21 |

Los cambios pequeños no se transfieren entre cortes ni entre protocolos. No se promovió ninguna señal ni se calibró una regla para memorizar julio; se mantuvieron los candidatos y combinaciones históricas de T002 en la [comparación consolidada](../experiments/t003/predictive-v2/models.csv).

## Firmas alternativas e identificación

Se conservaron las predicciones de una logística de mayo recalibrada en junio y se contrastaron las simulaciones con la firma real de julio: prevalencia, KS del score marginal y condicionado a cada clase, y diez tasas segmentadas. Cada componente de esta discrepancia descriptiva está en escala 0–1; su ponderación implícita no tiene interpretación de probabilidad.

| Escenario | Tasa % | KS marginal del score | RMSE contra tasas deciles de julio (pp) |
|---|---:|---:|---:|
| Observado | 28,40 | 0,0093 | — |
| Solo cambio de cartera | 18,63 | 0,0093 | 11,34 |
| Label shift puro | 28,40 | 0,0306 | 2,47 |
| Cambio común de logit | 28,54 | 0,0093 | 3,07 |
| Multiplicador común | 28,61 | 0,0093 | 2,92 |
| Efecto solo en el 30% superior | 28,57 | 0,0093 | 10,42 |
| Falsos positivos uniformes | 28,64 | 0,0093 | 7,12 |
| Exposición hipotética 28→31 días | 20,35 | 0,0093 | 9,54 |

Escenarios comunes, concentrado y etiquetado se ajustaron **en esperanza a la tasa real de julio**, como diagnósticos, no como pronósticos. El label shift puro reproduce mejor algunas tasas pero induce demasiado cambio marginal de score y no reproduce el KS negativo observado de **0,0341** (simulado **0,0039**). Se descartan como explicación única las versiones ensayadas de composición, concentración exclusiva y etiquetado uniforme; no se descarta etiquetado diferencial. En calibración el cambio de intercepto y pendiente resume el fenómeno, no demuestra mecanismo causal. Formalmente, observar `P(X)` no identifica `E_X[P(Y=1|X)]`: al mismo `P(X)` se le pueden asociar distintas probabilidades condicionales y distintos totales. El stress de X fijo y los ensayos de PACC/EM/HDy/LP ya ejecutados en T002 verifican este límite; no se reoptimizaron aquí. [Firmas completas](../experiments/t003/predictive-v2/alternative_signatures.csv).

## Auditoría del MAE y sensibilidad

Se reconstruyeron los scores de TADQ v6 a partir de los coeficientes agregados de T002 y el preprocesamiento del fold, sin reentrenar la logística compartida. Se verificaron hashes del train y del diccionario. Una segunda implementación sumó explícitamente por lote: coincide con T002 en los cinco folds a `1e−8`. Julio aporta **87,3%** de la suma de MAE rolling.

| TADQ v6 | Tasa real / predicha | Error pp | Real / predicho, clientes | MAE / cota | SD semillas | Brier / AUC / Log loss |
|---|---:|---:|---:|---:|---:|---:|
| Junio | 18,211% / 18,226% | 0,015 | 12 497 / 12 507 | 16,99 / 0,51 | 2,57 | 0,1374 / 0,7027 / 0,4366 |
| Julio | 28,398% / 18,358% | 10,040 | 19 460 / 12 580 | 343,99 / 343,99 | ≈0 | 0,1898 / 0,7259 / 0,5651 |
| Agosto | 19,364% / 18,436% | 0,928 | 13 267 / 12 631 | 32,95 / 31,78 | 1,22 | 0,1427 / 0,7092 / 0,4495 |

En julio prácticamente todo el MAE observado es sesgo global: la cota coincide porque los errores de los lotes tienen el mismo signo en las particiones evaluadas. Oráculo global uniforme **21,11**, con composición **19,77**; diferencia **1,34**. El exceso sobre la cota no es una descomposición aditiva causal: mezcla dispersión de composición, errores del score y realizaciones individuales. Con independencia condicional, la varianza individual sería `Σ pᵢ(1−pᵢ)` por lote, pero no hay observaciones repetidas para separar empíricamente esa varianza de error de propensión y dependencia común. Las semillas miden solo variabilidad de partición de este mes.

| Error macro superpuesto al oráculo de julio | 0,10 pp | 0,25 pp | 0,50 pp | 1 pp | 2 pp | 5 pp | 10 pp |
|---|---:|---:|---:|---:|---:|---:|---:|
| MAE, rango sobre signos | 19,95–20,02 | 20,95–21,16 | 24,20–24,91 | 36,26–36,58 | 68,52–68,53 | 171,31 | 342,62–342,63 |

Para MAE **20**, tolerancia macro bajo este simulador, por mes: **0,35–0,39 pp** junio, **0,095–0,112 pp** julio, **0,34–0,39 pp** agosto. Para **30**, julio toleró **0,74–0,78 pp**. Objetivos **10/15** no se alcanzaron ni centrando la tasa exactamente en el oráculo con este score; no son límites universales para otros modelos. Resultados condicionales a las etiquetas y particiones históricas, no garantías. [Sensibilidad](../experiments/t003/predictive-v2/sensitivity.csv) · [Objetivos](../experiments/t003/predictive-v2/goals.csv).

**Mejor resultado sin etiquetas del mes evaluado:** entre los candidatos con cobertura de los tres folds rolling, **TADQ v6, 131,31**. En julio aislado, el LP T002 (20 bins, tolerancia 0,03, sin etiqueta objetivo) llegó a **268,00**, pero se identifica ex post entre variantes, no tiene referencia válida en junio y da **209,30** en agosto con la misma especificación. No es un ganador desplegable. Con embargo, TADQ v6 obtiene **343,24 / 33,70** en julio/agosto. Rolling presume disponibilidad de la última etiqueta; el embargo reduce riesgo pero no prueba la latencia real. Septiembre sólo se usó en análisis de X.

## Matriz de evidencias

| Hipótesis | Evidencia a favor | Evidencia en contra / limitación | Métrica clave | Estado | Implicación predictiva |
|---|---|---|---|---|---|
| H1 Error de evaluación | — | Conteos y predicciones reconstruidos, doble cálculo | MAE julio 343,99 en ambos | REFUTADA | No cambiar MAE ni particiones |
| H1/H8 Diferencia en fuente de etiquetas | Efecto condicional grande y posibilidad lógica de ventanas distintas | CSV consistente; ninguna firma prueba el origen | Simular falsos positivos uniformes: RMSE 7,12 pp | PENDIENTE DE DATOS | Solicitar código de etiquetas, frecuencia de eventos y vintages RCC |
| H2 Shock visible en cartera | AUC bruto 0,703; hay estructura temporal | AUC 0,526 sin señales de calendario seleccionadas; diferencias también en otros pares | Septiembre vs agosto: AUC 0,509 reducido | PARCIALMENTE RESPALDADA | Drift de X como alerta, no como estimador de tasa |
| H3 Concentración en propensión alta | Top 3 aportan ~54% | Todos los deciles suben | +2,69 a +19,98 pp | RESPALDADA | Mantener score micro, no corregir exclusivamente la cola |
| H4 Enlace universal | Pendiente logística/cloglog útiles en la subida | Multiplicativo describe mejor la caída individual | 2,76 pp vs 1,22 pp, distintas transiciones | REFUTADA | No congelar un multiplicador de julio |
| H5 Composición explica mayor parte | Efecto simétrico pequeño positivo | Celdas, g-comp y pesos no se acercan a 10 pp | 0,03–0,19 pp | REFUTADA | Priorizar incertidumbre macro |
| H6 Señal interna transferible | Tarjetas, deuda múltiple y ventanas tienen asociación individual | Aporte incremental no se sostiene | Logística señales julio 344,87 vs 344,76 | NO IDENTIFICABLE | No promover señales de régimen con cuatro meses |
| H7 Estacionalidad de nuevos clientes | Hipótesis de calendario/liquidez plausible | Proxy de saldo no muestra agosto excepcional; no hay flujo homólogo | Índice robusto agosto +0,028 pp | PENDIENTE DE DATOS | No usar macro como gatillo hasta verificar objetivo, vintage y permiso |
| H8 Label shift puro | Reproduce parte de los deciles | Diferencias en score condicionado y marginal; X fijo no identifica Y | KS marginal 0,031 simulado vs 0,009 real | PARCIALMENTE RESPALDADA | Cuantificadores sólo como sensibilidad |
| H9 El error macro domina julio | Cota igual a MAE y oráculo mucho menor | El oráculo no es alcanzable ex ante | 343,99 vs 19,77 | RESPALDADA | Separar tasa y asignación; reportar dependencia del escenario |
| H10 Correcciones derivadas mejoran generalización | Alguna mejora puntual | No hay periodo nuevo ni consistencia | TADQ v6 131,31 vs mediana 135,95 | NO IDENTIFICABLE | Mantener ambos; no promover variante nueva |

## Decisión

Mantener TADQ v6 y mediana uniforme como respaldo. **Agregar un reporte de estrés macro separado de la predicción central**: publicar cómo cambian los conteos ante escenarios normal/elevado, y tratar divergencia de estimadores o drift como alerta de baja confianza, no como gatillo de un aumento automático. No asignar probabilidad al régimen alto con cuatro cortes. Próxima prueba con mayor valor: obtener de la organización una tabla de eventos agregada por día, criterios de deduplicación, fechas valor/publicación/cierre y más cortes comparables; congelar un protocolo antes de verlos. Sin eso no es posible decidir si hubo shock de demanda, señal externa faltante o cambio de construcción de `TARGET`.

### Reproducción y artefactos

Python 3.12, entorno bloqueado T001. Ejecutar con `PYTHONPATH=src OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2`. Scripts: `scripts/t003_drift.py`, `scripts/t003_outcomes.py` (`--links-only` para repetir solo el contraste), `scripts/t003_predictive.py`, `scripts/t003_macro.py` y `scripts/t003_consolidate.py`. Cada uno exige salida nueva con `--out`. Referencias locales: `experiments/t003/{drift,outcomes,links,predictive-v2,macro,summary}/`. Outputs agregados, sin filas de clientes. Pruebas `python -m pytest -q`: **37 aprobadas**. Se conservan los artefactos anteriores de T001/T002. No se generó ningún submission.
