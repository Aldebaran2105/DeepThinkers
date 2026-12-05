# Last 90 Minutes · Reto 3

Inicio 16:40 Lima; cierre 18:00 (zona inferida por sede). No iniciar ajustes nuevos desde 17:00. Proteger selección manual desde 17:40 a más tardar. A–E lanzados en paralelo, una hebra por línea y presupuesto conjunto de datos ~2,6 GiB ante ~4 GiB libres. No se abre septiembre durante selección ni se transfieren filas. No se hacen envíos.

- A: máximas proporciones de mezcla unilaterales, no estimadores identificados sin supuestos.
- B: discriminador referencia vs población con scores fuera de muestra, no clasificador Y tradicional.
- C: selección de anclas por estabilidad dentro de fuentes históricas, sin seleccionar por julio.
- D: aprendizaje de composición a macro fija, no corrección de residuos del sprint anterior.
- E: hipótesis estadística independiente y falsable.

Referencia continua rolling/embargo/normal: **122,80 / 179,63 / 17,30**. No mezclar ese panel con el panel entero de 14 lotes. [Controles archivados emparejados](../experiments/last90/archived_controls.csv): EBM, v6, v7, segmentado, ELSA directo/robusto, momentos, Revolution y confirmación. Los mismos cinco cortes ya fueron reutilizados. Límites de mezcla y resultados sintéticos no cuentan como mejoras de predicción. Una mejora concentrada en julio no justifica exportación por sí sola.

49 huellas del lock y cuatro CSV (20 lotes cada uno) verificados al inicio. `artifacts/LAST_90_MINUTES_UPLOAD/` preparada, vacía hasta promoción y réplica independiente.

**E · 16:43.** El ajuste por forma de cuantiles recupera la prevalencia bajo la perturbación afín común diseñada, pero sus perfiles históricos son planos. Con cap (saturado en los cinco cortes), **124,62 / 188,65 / 20,02**, por detrás del principal en las tres métricas. La versión directa solo gana en julio. No promover. [Pruebas](../experiments/last90/e/README.md).

**E2 · 16:45.** No entrenar un selector de fuentes: solo agosto rolling proporciona un pseudo-destino histórico con dos referencias previas. El nuevo diagnóstico de dependencia trivariada por clase no activó alertas en 12 comparaciones únicas: máximo **0,89 pp** de variación total frente al umbral práctico de 1 pp. Los empates en uso de tarjeta reducen sensibilidad; no se demuestra invariancia ni se genera una tasa nueva. [Resultados](../experiments/last90/e2/README.md).

**D · 16:44.** Brier centrado por mes, a macro del principal, pierde contra Brier ordinario y el principal en los cinco cortes en MAE14 entero operativo. Frente al principal: **+0,107 rolling y +0,083 embargo**; con macro oracular: **+0,091 y +0,125**. Sin TabR local ejecutable; transporte doblemente robusto ya evaluado y no resuelve julio. No promover. [Resultados](../experiments/last90/d/results.md).

**B · 16:44.** DEDPUL aproximado por fuente con scores fuera de muestra. La variante acotada obtuvo MAE14 entero **123,85 rolling / 177,03 embargo** frente a **122,55 / 179,89** del principal y **120,45 / 174,28** de ELSA con cap. El intervalo estimado sin relajación fue inconsistente en los cinco cortes; con 1 % de holgura excluyó la tasa real de agosto en ambos protocolos. El aparente beneficio en agosto con embargo no valida esa restricción; el mismo ajuste empeora agosto rolling. No promover. [Resultados](../experiments/last90/b/README.md).

**A · 16:45.** SuMPE recupera la tasa en sintético con un techo válido y ajustado. Los límites unilaterales simples ampliados contienen las tasas históricas, pero miden **47–49 pp** de ancho. El techo posterior histórico más estricto produce límites empíricos incompatibles en 5/5 cortes. Su estimador puntual bilateral sin cap gana julio rolling pero pierde el bloque completo (161,05 frente a 122,55 MAE14). Con cap queda en **123,92 rolling / 180,13 embargo**, frente a **122,55 / 179,89**. No promover ni interpretar como prevalencia identificada. [Resultados](../experiments/last90/a/README.md).

**C · 16:45.** Las anclas financieras no movieron la mediana de fuentes en ninguno de los cinco cortes, aun sin el filtro de validación interna. Los intervalos bilaterales de clase condicional promediaron **33,19 pp** de ancho y contuvieron al principal. Un supuesto de estabilidad del posterior regional falló por **12,41 pp** en julio pese a que su intervalo agregado contenía la verdad. No promover. [Pruebas](../experiments/last90/c/REPORT.md).

**Integración A+B+C · 16:48.** Se combinaron únicamente las restricciones de los brazos ya fijados, como diagnóstico retrospectivo. A+C contiene tanto al principal como a la tasa observada en 5/5 cortes, con intervalos de **25,66–41,10 pp**. Al añadir B con holgura de 1 %, los intervalos se estrechan, pero excluyen simultáneamente al principal y a la verdad en ambos cortes de agosto. Con holgura 0, los cinco conjuntos quedan vacíos; con 2 %, todos contienen otra vez al principal y la verdad y la amplitud media es **26,93 pp**. No hay base para convertir la intersección en punto de predicción, validar cobertura privada o ajustar la holgura al resultado. [Intersecciones](../experiments/last90/interval_intersection_diagnostic.csv) · [Sensibilidad](../experiments/last90/interval_sensitivity_diagnostic.csv).
