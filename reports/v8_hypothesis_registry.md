# TADQ v8 · Registro de hipótesis

Presupuesto congelado: dos particiones de anclas, nueve controles sintéticos, un enlace alternativo, dos tendencias y tres escalas bayesianas. Semilla 2026 y diez particiones históricas. No hubo barrido de anclas ni uso de septiembre para seleccionar. Los cinco folds completos se ejecutaron de forma exploratoria, no como confirmación G3 de candidatos que hubieran superado G2. Los tiempos de H1/H4 comparten ejecución; no se imputan tiempos no medidos a H2/H7.

| ID | Hipótesis | Supuestos | Screening | Evidencia | Estado | Decisión | Costo |
|---|---|---|---|---|---|---|---|
| H1 | Conditional EM | Invariancia de A dado Z,Y y separación | ENT condicionado a RCC, RCC condicionado a ENT | ENT llega a 30,20 % en julio y 38,73 % en agosto; intervalos anchos | `REJECTED` | No adaptar en producción | Dos particiones, nueve mundos |
| H3 | Recuperación temporal | Ventanas anidadas, agregados y denominadores comparables | Inventario y reconstrucción hipotética de momentos | 2,46–3,72 % varianzas imposibles bajo convención poblacional | `BLOCKED_BY_INFORMATION` | No crear una serie falsa | 49 entradas del diccionario; 10 chequeos corte×ventana |
| H2 | SJS/SEES | Subconjunto escaso interpretable e identificable | Revisión y reutilización H1 | No se demostró estabilidad suficiente de la mezcla | `BLOCKED_BY_INFORMATION` | No implementar SEES ni buscar subconjuntos ex post | Revisión, sin fit |
| H4 | Intensidad mensual | Enlace cloglog con efecto temporal, no supervivencia | Misma matriz, L2 y macro, más brazo con su macro | Oráculo 17,922 frente a 17,890; sin mejora | `REJECTED` | No ampliar a riesgos latentes | Un ajuste por fold; ~34 s acumulados hasta la primera predicción |
| H5 | Tendencia amortiguada | Pendiente estable con ≥3 cortes | Theil–Sen y pendiente local, amortiguación 0,25 | MAE 128,23 y 138,43 vs 126,07 | `REJECTED` | Sin tendencia | Dos fórmulas sobre tasas |
| H6 | Innovación mensual Student-t | Tasas intercambiables condicionalmente a ubicación, escala fija | Cuadratura 1D y tres escalas | Mediana agosto 18,37–20,82 %; ninguna mejora rolling | `INCONCLUSIVE` | Solo sensibilidad de incertidumbre | Tres cuadraturas por fold |
| H7 | Aprendizaje agregado directo | Particiones aleatorias; transferencia entre meses | Identidad finita y revisión del control v7 | Cuadrático centrado equivale a varianza residual; bolsas no aportan meses | `REJECTED` para cuadrático; `BLOCKED_BY_INFORMATION` para redes | Sin nuevo fit | Reutilización y derivación |
| H8 | Fiabilidad de CPS | Soporte y región de compatibilidad informativa | Tolerancias TV 0,01/0,02/0,05 y control X fija | 0/10 adaptaciones pasan; mismo estimador en dos mundos con tasas distintas | `ACCEPTED` como diagnóstico | No integrar: solo devuelve v7 | Reutiliza mezclas H1 |

| Hipótesis | G0 | G1 | G2 | G3 | G4 / resultado |
|---|---|---|---|---|---|
| H1 | Viable bajo invariancia | Positivos sintéticos pasan | No robusta a violaciones ni referencias | Cinco folds exploratorios, sin promoción | Descartada |
| H3 | Exactitud no certificable | Inconsistencias de momentos | No procede | No procede | Bloqueada |
| H2 | Comparte supuesto crítico | Evidencia H1 insuficiente | No procede | No procede | Bloqueada |
| H4 | Viable para al menos un evento | Sin mejora a macro fija | Ablación macro negativa | Cinco folds exploratorios | Descartada |
| H5 | Viable con fallback | No mejora | Pendientes sensibles a pares | Cinco folds exploratorios | Descartada |
| H6 | Viable como modelo de sensibilidad | Priors dominantes | Sensibilidad cuantificada | Cinco folds exploratorios | No integrar |
| H7 | Redundante para cuadrático centrado | No refit | No procede | No procede | No integrar |
| H8 | Viable para fiabilidad observable | Rango y soporte | Control negativo pasa | Fallback en cinco folds | Diagnóstico, no candidato |
