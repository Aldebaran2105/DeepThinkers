# Registro y matriz · investigación autónoma

**Lectura:** `P/V` = potencial macro y micro (`A` alto, `M` medio, `B` bajo, `—` diagnóstico) / viabilidad práctica (`sí`, `lim`, `no`). `D` = deduplicación/derivación G0; `S` = prueba nueva G1; `P` = diagnóstico, ablación o estrés nuevo G2, no promoción; `R` = evidencia reutilizada; `F` = abierto fuera del presupuesto. No se certificó un G3 confirmatorio ni se promovió un G4. Runtime compartido (`mix`, `micro`, `macro`, `estrés`) en checkpoints; `—` = no medido separadamente. Un método puede ser viable matemáticamente y no estar identificado para esta cartera.

| ID | Hipótesis | P/V | Prueba mínima | Resultado | Decisión | Runtime |
|---|---|---|---|---|---|---|
| H01 | Semántica | M/M sí | R: inventario y diccionario | Saldos no son flujos; ENT no equivale a RCC; municipal no equivale a ENT | ACCEPTED diagnóstico | — |
| H02 | Renovación | B/M sí | R: plazo, avance y saldo | T003/v7: sin mejora transferible; TARGET no distingue motivos | REDUNDANT | — |
| H03 | Intensidad normalizada | B/M lim | R: desembolsos/meses activos | Ventanas nominales, denominador efectivo no certificado; señal ya probada | REDUNDANT | — |
| H04 | Histórico vs actual | B/M lim | R: inventario v8 | No se restan stock, flujo y ventanas de universos distintos | BLOCKED_BY_INFORMATION | — |
| H05 | Clústeres financieros | B/M sí | F: comparación con celdas fijas | Una agrupación no aporta una nueva observación de demanda; micro abierto | INCONCLUSIVE | — |
| H06 | Dependencia conjunta | M/M sí | S: residuo conjunto frente a producto de márgenes | Corte grande no implica diferencia de dependencia grande en el cruce probado | ACCEPTED diagnóstico | — |
| H07 | Colas | B/M sí | R: p95 de mayo y masas T003 | Cambios de cola pequeños; no buscar umbrales ex post | REDUNDANT | — |
| H08 | Cohortes | M/M sí | S: avance × tarjeta, shrinkage fijo | Transporte de composición pequeño frente al shock; no es un panel | ACCEPTED diagnóstico | — |
| H09 | Faltantes conjuntos | B/M lim | R: estrés v7 | Calidad sí; patrón como proxy temporal no defendible | INCONCLUSIVE | — |
| H10 | Escalas financieras | B/M sí | R: logs, winsor, flags v7 | Guardia justificada; no es una nueva fuente macro | REDUNDANT | — |
| H11 | GLS | A/B lim | S: vistas fijas y estabilidad histórica | Test indirecto de representación; no red adversarial | INCONCLUSIVE | mix |
| H12 | Representación invariante aprendida | A/M lim | F: condicionada a H11/H22 | No hay validación externa de invariancia; no alinear marginales | INCONCLUSIVE | — |
| H13 | Multivista | A/B sí | S: cinco vistas + pool | Comparar tasas y errores; acuerdo no implica independencia | REJECTED como estimador | mix |
| H14 | DFM kernels | A/B sí | S: RFF multivariado, 32 por vista | No aporta generalización estable; no es un kernel cruzado entre todas las familias | REJECTED | mix |
| H15 | Momentos | A/B sí | S: proyección euclidiana, brazo lineal | Un ajuste bueno no descarta sesgo paralelo | REJECTED como estimador | mix |
| H16 | Contaminación | M/— sí | P: regiones a 1/2/5 % | Cotas bajo mezcla, no cobertura inferencial | ACCEPTED diagnóstico | mix |
| H17 | OT | M/B lim | D: separar alineación vs identificación | Geometría no añade restricción sobre TARGET sin invariancia | REDUNDANT como solución macro independiente | — |
| H18 | Energía | M/B sí | D: distancia de energía como MMD/DFM | Otra norma no constituye evidencia independiente; no implementada | REDUNDANT para la pregunta de información | — |
| H19 | Friedman | M/B sí | F: brazo CDF de scores | Criterio alternativo, no réplica exacta; no priorizado por limitación compartida | INCONCLUSIVE | — |
| H20 | Sweep/TSMax | M/B sí | F: varios umbrales vs DFM | Sensibilidad de denominadores compartida; no implementado | INCONCLUSIVE | — |
| H21 | Clasificadores múltiples | M/M sí | R/F: ensamble T005; restricciones conjuntas no probadas | Ganancia micro anterior pequeña; no tratar scores como independientes | INCONCLUSIVE | — |
| H22 | Selección estable | A/B lim | S: razón separación/drift en historia | Es filtro exploratorio; con un mes no se puede verificar, no se eligió vista por validación | INCONCLUSIVE | mix |
| H23 | Mezcla semiparamétrica | M/B lim | D: perfiles y contaminación | Sin restricción nueva el ajuste flexible deja tasas compatibles distintas | BLOCKED_BY_INFORMATION | — |
| H24 | Identificación multivista | M/— sí | P: intersección de regiones | Marginalmente necesaria, no suficiente para una ley conjunta | ACCEPTED diagnóstico | mix |
| H25 | CPS/SJS | A/B lim | R: v8 y nueva prueba de vistas | No se encontró ancla verificable para reabrir | REDUNDANT por ahora | — |
| H26 | Prevalencia estandarizada | M/B sí | S: X histórica común y transporte acotado | Comparada contra v7 en cinco folds | REJECTED | macro |
| H27 | Localización robusta | M/B sí | S: winsor fijo 25 % | Sensible a historia corta; no promovido | REJECTED | macro |
| H28 | Promedio macro | M/B sí | R: 50:50/partial pooling | Pesos fijos previos sin transferencia; no ajustar nuevos ex post | REDUNDANT para las mezclas ya hechas | — |
| H29 | Persistencia | A/B no | D: tiempo suficiente para transiciones | Solo un shock observado; escenarios no estiman transición | BLOCKED_BY_INFORMATION | — |
| H30 | Nivel local | M/B lim | R/D: última, mediana, tendencia v8 | Ruido de nivel frente a innovación no separable con evidencia temporal | BLOCKED_BY_INFORMATION para dinámica aprendida | — |
| H31 | Incrementos | M/B sí | R: pendiente local amortiguada v8 | 138,43 rolling; no repetir | REDUNDANT | — |
| H32 | Empirical Bayes | M/M lim | R: partial pooling y Student-t | Escala y prior dominan; modelo segmentado aún abierto | INCONCLUSIVE | — |
| H33 | Pérdida asimétrica | M/B lim | D: decisión empírica | MAE oficial simétrico; distribución sí puede ser asimétrica | REDUNDANT con H58 bajo MAE | — |
| H34 | BMA | M/B lim | R/D: escenarios y sensibilidad de priors v8 | No hay pesos de régimen verificables | BLOCKED_BY_INFORMATION | — |
| H35 | Macro robusto adversarial | M/B sí | R: T006 minimax | Menor peor caso a gran costo en meses normales | ACCEPTED diagnóstico, no forecast | — |
| H36 | Indicadores internos | A/B lim | R: siete señales T003 | Sin relación transferible para ajustar regresor macro | BLOCKED_BY_INFORMATION para ajuste macro | — |
| H37 | Calendario | M/B no | R: T003 | Julio/agosto tienen 31 días; exposición operativa no observada; no fecha como predictor | BLOCKED_BY_INFORMATION | — |
| H38 | Ventana histórica | M/B sí | R: recencia/exclusión previa | Eliminar julio ex post no es validación | REDUNDANT para ventanas probadas | — |
| H39 | Ancla macro | A/B sí | P: ablación con tres scorers | Macro v7 fija para comparar composición; protección en estrés | ACCEPTED control | micro/estrés |
| H40 | Group DRO | B/M lim | F: peor riesgo condicionado al nivel mensual | Dos dominios en un rolling y tres en el último; no escalar sin señal previa | INCONCLUSIVE | — |
| H41 | V-REx | B/M lim | F: penalidad sobre pérdida mensual | No confundir diferencias irreducibles de prevalencia con fragilidad | INCONCLUSIVE | — |
| H42 | IRM | B/M lim | D: dominios informativos | No hay evidencia para identificar predictor invariante por intervención | BLOCKED_BY_INFORMATION para identificación | — |
| H43 | Anchor regression | B/M lim | D: anclas e intervenciones respaldadas | Mes como agrupación no certifica intervención causal ni shift arbitrario | INCONCLUSIVE | — |
| H44 | GAM | B/M sí | R: splines T005 | Ganancia oracular 0,02 vs v6; EBM no probado | INCONCLUSIVE | — |
| H45 | Semiparamétrico | B/M sí | S: logística + boosting residual | Media temporal removida; macro fija; no confundir con árboles PCC | REJECTED como entrega | micro |
| H46 | Interacciones | B/M sí | R: v7, cuatro interacciones | Ganancia oracular ≈0,02; no barrer pares | REDUNDANT para pares históricos | — |
| H47 | Multi-task | B/M lim | F: pooling de pendientes | La transferencia de desviaciones no está verificada | INCONCLUSIVE | — |
| H48 | Expertos | B/M lim | F: expertos con pooling | Postestratificación simple previa no apoya escalar | INCONCLUSIVE | — |
| H49 | Ruido de etiquetas | B/M lim | R: escenarios T003 | Ni identifican ruido ni justifican modificar TARGET | INCONCLUSIVE | — |
| H50 | Multicalibración | B/M lim | F: calibración agrupada OOT | Pocos cortes de calibración; no usar contemporáneo | INCONCLUSIVE | — |
| H51 | Calibración flexible | B/M lim | F: isotónica OOT | No calibrar con un corte de régimen extremo como única prueba | INCONCLUSIVE | — |
| H52 | Ranking | B/M sí | R: T005, rankings AUC vs oráculo | AUC mayor no implica mejor MAE; ranking específico no entrenado | INCONCLUSIVE | — |
| H53 | Foundation models | B/M lim | D: datos, licencias y costo | Sin compatibilidad verificada del preentrenamiento, no descargar ni subir datos | BLOCKED_BY_INFORMATION | — |
| H54 | Varianza residual | B/M sí | P: ridge centrado y comparador no lineal | Medida a tasa oráculo y bajo estrés; no ganó señal material | REJECTED como entrega | micro/estrés |
| H55 | Proyección de composición OOF | B/M lim | F: slope positiva en mes previo OOT | Ridge de esta ronda no es stacking OOF; no declararlo ejecutado | INCONCLUSIVE | — |
| H56 | Bernoulli condicional | B/M sí | R: convolución v7 | Equivalencia de ley bajo tilting; no de medias y medianas | REDUNDANT como reejecución | — |
| H57 | Medianas Poisson-binomial | B/M sí | R/D: v7 y criterio marginal | Aproximación previa sin mejora; exacto a escala oficial no reejecutado | INCONCLUSIVE | — |
| H58 | Mediana de regímenes | A/B lim | R: T007 | Mezclar CDF sí; pesos no respaldados, no seleccionarlos por MAE de agosto | BLOCKED_BY_INFORMATION como forecast | — |
| H59 | Control variates | B/M sí | D: proyección residual | Misma proyección de segundo orden; no fuente adicional | REDUNDANT | — |
| H60 | Postestratificación | B/M sí | R: v7 y cohorte simple | Peor oráculo previo; cohorte nueva es diagnóstico macro | REDUNDANT para implementación previa | — |
| H61 | Shrinkage micro | B/M sí | R: v7 y T001 con amplitud fija | Falta validar slope OOT H55 | INCONCLUSIVE | — |
| H62 | Enteros | B/B sí | S: costo marginal y contraejemplo exacto | Redondear media no siempre óptimo; no ganancia demostrada a escala oficial | ACCEPTED derivación | — |
| H63 | Pérdida analítica | B/M sí | P: identidad varianza + H77 | Cuadrático centrado exacto; MAE no equivalente en general | ACCEPTED derivación | — |
| H64 | Distribución de conteos | M/M lim | R: redes de bolsas y v7 | Pseudo-lotes no son nuevos regímenes ni dan cobertura temporal | BLOCKED_BY_INFORMATION | — |
| H65 | Concept shift | A/— sí | P: H76 y cota L1 | Tasa no identificada con X fija; menor cambio L1 igual a diferencia de medias | ACCEPTED diagnóstico | — |
| H66 | Controles negativos | M/— lim | D: restricción con evidencia semántica | No hay control negativo causal certificado; usar falsación matemática H76 | BLOCKED_BY_INFORMATION | — |
| H67 | Sobreidentificación | M/— sí | P: residuo ortogonal y regiones | Conflicto refuta modelo; residuo cero no lo valida | ACCEPTED diagnóstico | mix |
| H68 | Selección | M/— sí | S: dispersión entre vistas/métodos | No confundir dispersión con intervalo predictivo | ACCEPTED diagnóstico | mix |
| H69 | Conformal | M/— lim | D: intercambiabilidad temporal | Con cuatro periodos no certificar cobertura por semillas | BLOCKED_BY_INFORMATION | — |
| H70 | Abstención | M/M sí | P: guardia v7 y perturbaciones | Mantener fallback; gate histórico DFM no se despliega | ACCEPTED control | estrés |
| H71 | Transferencia de familias | B/M lim | P: quitar ENT y cobertura | Compara resistencia de scorers, no entrena un experto de reemplazo | INCONCLUSIVE | estrés |
| H72 | Soporte efectivo | M/— lim | R: ESS T003 y soporte v8 | Soporte categorizado/marginal no certifica soporte fino | INCONCLUSIVE | — |
| H73 | Construcción TARGET | M/— lim | R: firmas sintéticas T003 | No identifica qué ocurrió; no alterar etiquetas | INCONCLUSIVE | — |
| H74 | Decisión por escenarios | M/— sí | R/P: T006 y panel emparejado de estrés | Proteger shock tiene costo; panel no asigna probabilidades | ACCEPTED diagnóstico | estrés |
| H75 | Límite de información | A/M sí | P: oráculos, residual y H77 | Límite condicionado al total y experimento, no Bayes universal | ACCEPTED diagnóstico | micro |
| H76 | Shock paralelo invisible para DFM | A/— sí | S: controles positivo/paralelo/ortogonal | Residuo cero con sesgo; residuo positivo con tasa correcta | ACCEPTED falsación | — |
| H77 | Margen de mejora a total fijo | M/M sí | P: identidad exacta y checkpoints | Cero en julio rolling a precisión numérica, no cero en meses normales | ACCEPTED diagnóstico | — |
