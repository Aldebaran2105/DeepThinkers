# Defensa técnica · Preguntas del jurado

**¿Por qué no usar CatBoost directamente?** Su PCC tuvo 113,38 en agosto frente a 32,95 de v6. Un modelo puede mejorar el orden de los clientes y estar mal calibrado en nivel para un mes nuevo. Las comparaciones a tasa fija prueban si ese ranking ayuda donde realmente importa: la asignación entre lotes.

**¿Qué explica el error de julio? ¿Por qué no eliminarlo?** Es el corte para desembolsos de agosto. La tasa subió 10,19 pp; solo 0,03–0,19 pp corresponden a composición observable en T003. El MAE de v6 coincide con el límite por sesgo global, 343,99. Eliminarlo falsearía la incertidumbre; sí se puede aislar como diagnóstico, reportando siempre los resultados completos.

**¿Qué permite inferir una muestra de cuatro meses?** Mucho sobre riesgo individual dentro de una cartera y poco sobre el nivel mensual futuro. Los pseudo-lotes son particiones repetidas de los mismos clientes, no periodos nuevos. Embargo prueba otra información disponible, y LOMO transferencia, no anticipación. Agosto ya fue observado. No queda un holdout temporal que permita afirmar una victoria prospectiva.

**¿Cómo evitan leakage y sobreajuste?** El diccionario delimita las características; no se utilizan ID, fecha directa, orden ni lote como predictores. Los modelos y transformaciones se ajustan con el historial permitido en cada fold, separando embargo y LOMO. Se retienen las diez semillas de los experimentos previos y se registran también los resultados negativos. El objetivo agregado usa lotes distintos de los de validación. No se consultó ni se ajustó al leaderboard. La disponibilidad real de RCC y etiquetas consecutivas sigue sin certificar.

**¿Y si X no cambia pero TARGET sí?** No existe solución identificada sin supuestos adicionales. Se puede fijar X y cambiar el intercepto de `P(Y=1|X)`; cambia el conteo sin cambiar los insumos de inferencia. T002 verificó esta construcción para cuantificadores. No se deben leer los escenarios como probabilidades del próximo régimen.

**¿Qué es innovador?** La contribución aplicada consiste en medir qué se gana al cambiar la propensión con la misma tasa y en contrastar decisiones sobre conteos bajo shocks comunes. El Huber agregado y la mediana de mezcla son adaptaciones y pruebas de hipótesis, no algoritmos inéditos.

**¿Qué parte aporta más valor?** La tasa. El oráculo de julio con composición obtuvo 19,77 y sumar 1 pp de error global llevó el MAE a 36–37. Mejorar la forma de las probabilidades no elimina el sesgo global. Véase la sensibilidad de T003 y T006.

**¿Qué pasa con otra cartera?** Se puede inferir sobre otros tamaños y lotes con el mismo esquema y corte, pero no extrapolar la calibración a otra entidad o fecha. El test sintético perturba X, etiquetas y lotes por separado; no demuestra generalización real. Errores de columnas se rechazan, categorías nuevas se codifican sin refit y existe una entrega uniforme de respaldo que tampoco resuelve shocks de demanda.

**¿El score de Kaggle está comprobado?** No. Validación de formato y reproducibilidad no significan conocimiento del MAE futuro. No se enviaron los archivos.

**¿Por qué no promover un candidato con J menor?** Huber de interceptos logra J 212,12 frente a 217,31 de v6, pero solo cambia la decisión en agosto, un mes ya conocido. La mezcla con peso de shock 40 % obtiene J 203,02, pero ese peso no se puede estimar con confianza y empeora el mes de junio. Elegir la mejor J de varias hipótesis en tres meses no genera un holdout.

**¿Está al alcance MAE 15?** No se demostró. Aun imponiendo la tasa real, el mejor scorer de los probados promedió 17,80. No es una cota universal: depende del scorer, la partición y los meses. La distribución real de octubre puede ser más o menos favorable.
