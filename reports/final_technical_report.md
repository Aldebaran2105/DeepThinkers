# TADQ · Informe técnico del Reto 3

## Decisión que se debe tomar

Estimar cuántos clientes de cada lote tendrán al menos un desembolso de consumo el mes siguiente. La variable supervisada es binaria por fila, pero la decisión es un vector de conteos penalizado por MAE. Un umbral de clasificación no resuelve este problema. Bajo una distribución predictiva defendible, la mediana marginal minimiza pérdida absoluta por lote; bajo suma de Bernoullis aproximadamente simétrica la media está cerca. No sabemos la distribución del régimen futuro.

Se separan la tasa total (nivel macro) y el perfil relativo (composición micro). v6 estima `logit(p_it)=f(X_it)+α_t` con `f` lineal regularizada, aprende `α_t` separados solo en entrenamiento y usa su mediana en un mes futuro. El lote solo interviene para sumar los scores. La mediana histórica uniforme evita el modelo micro y sirve de respaldo, no de detector de shocks. La restricción de exportación es `0 ≤ cuenta_l ≤ tamaño_l`; el redondeo preserva el total entero.

## Lo que los datos permiten afirmar

Las tasas de mayo a agosto son 18,16 / 18,21 / 28,40 / 19,36 %. El corte de julio corresponde a desembolsos de agosto. En T003, composición observable dio 0,03–0,19 pp de un salto de 10,19 pp; subieron los diez deciles. No se certifica si el resto fue cambio de demanda, variables no observadas o etiquetado; no se encontró un predictor adelantado transferible. Con X idéntica y distintos `P(Y|X)` se obtienen tasas distintas: la cuantificación marginal no puede superar esta no identificación sin supuestos verificables.

Para cualquier vector en lotes, `MAE ≥ |Σ estimados − Σ reales|/L`. En julio la igualdad se alcanza al estar todos los errores del mismo signo. Como diagnóstico, el oráculo de tasa baja el MAE de v6 a 19,77 en julio; equivocarse en 1 pp sobre el oráculo lo sube a 36–37. El residuo sobre la cota no se reporta como componente independiente. La varianza residual bajo Bernoulli condicional y la varianza bajo partición de residuales fijos son objetos distintos. Por ejemplo, en el segundo caso, con lote ≈3 412 y tasa exacta, para un MAE normal aproximado de 15 se necesitaría `Var(e) ≈ 0,109`, no solo una mejora en AUC. Esta es una referencia de magnitud bajo normalidad, no una frontera estadística garantizada.

## Evidencia y trazabilidad

| Pregunta | Evidencia |
|---|---|
| ¿Qué cambió en julio? | [T003: forensia, mecanismos y segmentos](t003_july_forensics.md) y [descomposición](../experiments/t003/outcomes/waterfall.png) |
| ¿Qué se gana cambiando propensión con macro fija? | [T005: modelos a tasa común y varianza residual](t005_micro_optimization.md) |
| ¿Qué suponen las alternativas macro? | [T006: ubicaciones robustas, similitud y escenarios](t006_macro_optimization.md) |
| ¿Ayuda optimizar el MAE más directamente? | [T007: BCE + Huber agregado y mediana de mezcla](t007_research_innovation.md), [referencias](references.md) |
| ¿Cuál es el aporte de cada cambio? | [T008: ablaciones](t008_integrated_optimization.md) y [tabla maestra](../experiments/competitive-summary-v2/experiment_master.csv) |
| ¿Dónde falla? | [T009: generalización y stress](t009_generalization.md) y [benchmark visual](../experiments/competitive-summary-v2/benchmark.png) |
| ¿Cómo se elige y verifica la entrega? | [Protocolo reproducible](competitive_reproduction.md), [defensa](jury_questions.md) |

**Real y retrospectivo:** los tres folds rolling, dos con embargo y LOMO (que no es pronóstico cronológico). **Oracular:** la tasa observada impuesta al scorer, útil para aislar composición. **Sintético:** perturbaciones, simulaciones Bernoulli y escenarios; no cuentan como meses nuevos. Agosto se había evaluado antes de este programa. No hay evidencia confirmatoria independiente ni puntuación de Kaggle conocida.

## Aplicación operativa

Los conteos sirven para dimensionar capacidad o comparar escenarios de campaña, no para decidir elegibilidad crediticia por cliente. Una revisión del pronóstico necesitaría fechas de consolidación de etiquetas y fuentes RCC, además de evidencia de una señal de régimen disponible al corte. Drift o desacuerdo pueden motivar revisión, no un cambio automático de tasa. Un escenario +10 pp es útil para planificar contingencia sin elevar por defecto el pronóstico central.

## Resultado para entrega

**TADQ v6** conserva 131,31 de media rolling y 343,99 de peor mes. Su MAE micro oracular medio es 18,00. Huber de interceptos y la mediana de mezcla son mejores retrospectivamente, pero la primera solo se distingue de v6 en agosto y la segunda necesita un peso de shock sin evidencia transferible. No se promueven. Los detalles de selección y robustez están en [T010](t010_final_selection.md).

La tasa central de octubre estimada con todo el historial oficial permitido es **19,065812 %** (13 012 clientes); la referencia uniforme es **18,787643 %** (12 822). La principal fragilidad de v6 es la falta estructural de campos de amortización o las alteraciones fuertes de escala, no el formato del exportador. La uniformidad conserva estabilidad frente a esos fallos, pero no protege del error de nivel de demanda. Ver [instrucciones de validación](competitive_reproduction.md).

**Alcance del programa:** no se agotaron todas las variantes sugeridas. Elastic Net, EBM, expertos, restricciones monotónicas, calibradores OOT separados, una posterior bayesiana y matching con density ratios no se reentrenaron en esta ronda. Las ganancias micro observadas no justificaron ensanchar la búsqueda; cuatro meses tampoco sustentan estimar una ley de regímenes. De los métodos nuevos, el mejor contraste que merece validación futura es Huber sobre interceptos. La guardia operativa solo alerta sobre faltantes; no constituye un sistema completo de control de calidad. Conservar T001–T003 permite comparar otras vías sin reclamar pruebas que no se hicieron.

## Autoevaluación crítica (0–10)

| Criterio | Nota | Evidencia |
|---|---:|---|
| Rendimiento | 5 | Mejora la mediana retrospectiva, pero falla en julio y no demuestra MAE <15. |
| Generalización demostrada | 2 | Solo tres meses rolling ya conocidos; no hay holdout nuevo. |
| Robustez | 5 | Respaldo uniforme e invariancia operativa; v6 es frágil ante faltantes estructurales. |
| Originalidad aplicada | 6 | Medición macro–micro y pruebas de decisión con shocks; no implica un algoritmo nuevo. |
| Fundamentación matemática | 8 | Cotas exactas, distinción de varianzas y evaluación de supuestos; algunas pérdidas simuladas usan aproximaciones. |
| Prevención de leakage | 8 | Separación temporal, sin claves como variables ni ajustes al ranking; latencias reales no verificadas. |
| Control de sobreajuste | 7 | Búsqueda pequeña, seeds fijas y no se eligió el mejor J ex post; mismos pocos cortes. |
| Interpretabilidad | 8 | Tasa y composición separables; los coeficientes no prueban causalidad. |
| Reproducibilidad | 9 | Entradas/código con hashes, checkpoints, validación independiente y CSV idénticos tras refit. |
| Viabilidad competitiva | 6 | Dos archivos listos; no se conoce el score ni la posición en Kaggle. |
