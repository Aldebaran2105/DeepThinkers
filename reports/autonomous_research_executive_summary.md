# Beyond TADQ v8 · Resumen ejecutivo

**Conservar TADQ v7. No se justifica otra submission ni un CSV nuevo.** Ninguna alternativa mejoró la estimación de demanda y la asignación por lote lo suficiente como para cambiar el candidato congelado.

| Pregunta | Resultado |
|---|---|
| ¿Cuánto se investigó? | **77 hipótesis analizadas**: 75 del catálogo y dos nuevas. **13** bloqueadas por información, **15** redundantes; **25** cubiertas por pruebas o diagnósticos nuevos (13 en screening y 12 con diagnóstico, sensibilidad o estrés adicional). Los IDs comparten experimentos: **16 variantes predictivas** en cinco folds; cero finalistas promovidos. |
| ¿Qué hipótesis nuevas aportaron? | **H76:** un cambio paralelo a la separación de clases puede dar tasa equivocada con ajuste perfecto. **H77:** a total fijo, la diferencia entre el MAE y su cota por sesgo global mide cuánto podría mejorar como máximo la asignación. En julio, ese margen fue **cero** en los pseudo-lotes evaluados. |
| ¿Cuál fue el mejor resultado macro? | **v7** sigue siendo la opción defendible. El DFM RFF conjunto ganó en embargo (**161,66 vs. 189,00**) y redujo el MAE de julio rolling **344,09→293,93**, pero empeoró agosto **17,11→110,47**. Cerró con **140,53 rolling** y **3,95 pp** de error macro medio, frente a **126,07** y **3,36 pp** de v7. |
| ¿Cuál fue el mejor resultado micro? | **Boosting residual a tasa v7:** oráculo rolling **17,89→17,81** (−0,078; **−0,43 %**), con menor varianza en los cinco folds. En el MAE real rolling ganó **0,034 clientes/lote (0,027 %)** y en embargo perdió **0,006**. No alcanzó el criterio de 0,5 clientes de ganancia oracular para ampliar el modelo. |
| ¿Qué línea negativa fue más informativa? | Las cotas de contaminación dependen de celdas raras. Tras agruparlas sin etiquetas objetivo, la región de julio todavía fue **8,75–27,60 %** con 5 % de contaminación; no es un intervalo de confianza. El cruce avance×tarjeta solo transportó **+0,045 pp** de composición en julio. |
| ¿Qué candidato queda? | **v7**, congelado en 13 319 clientes. Frente a v6 reduce **5,24** clientes/lote en rolling (**3,99 %**) y **5,21** en J, pero empeora **0,53** en embargo. Su score oficial sigue desconocido. |

**Límite:** los cinco folds reutilizan cuatro cortes etiquetados; las diez semillas no añaden meses. No se encontró una forma fiable de anticipar otro julio con el dataset disponible. La calibración de amplitud fuera de tiempo sigue abierta, pero las ganancias micro observadas y los pocos cortes de referencia no justifican ampliar la búsqueda ahora.

**Control:** 48 pruebas aprobadas; v6 y v7 intactos. No se puntuó la cartera oficial con variantes nuevas, no se consultó el leaderboard y no se envió nada.

[Informe técnico](autonomous_research_report.md) · [Registro y matriz H01–H77](autonomous_research_registry.md) · [Tabla maestra](../experiments/autonomous/experiment_master.csv)
