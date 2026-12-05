# Registro de hipótesis · Multisource

Todos los resultados temporales son exploratorios. `Probado` no significa validado prospectivamente.

| Bloque | Contraste | Estado y evidencia |
|---|---|---|
| A01–A04 | Errores firmados, tasas/masa por fuente, controles de protocolo | Probado. KDEy de aceleración comparte scorer y referencias con los demás cuantificadores de su rama; el acuerdo de signo no es replicación independiente. La sobreestimación también aparece con representaciones y referencias distintas. |
| B01–B07 | Pool por registros, pesos comunes uniformes o por tamaño, pesos Huber alrededor del medoide conjunto, mediana por coordenada, mediana de tasas y ponderación por precisión aproximada | Probado. El cambio de ponderación por clase no basta. La mediana por fuente mejora el RFF original; menor transferencia en score/hojas y KDE. El peso de precisión no modela la matriz de covarianza completa. |
| C01–C06 | Ridge compartido/específico por clase a dos intensidades; pérdidas perfiladas y envolventes convexas separadas | Probado; no recupera robustamente la demanda. La banda expresa compatibilidad relativa al mejor ajuste, no cobertura ni validez de las envolventes. L1/elastic net no ampliados. |
| D01/D04 | Retiro de cada fuente, retiro por clase, regla robusta insensible a permutación | Probado. Retirar julio afecta RFF, pero no siempre elimina el sesgo. Los tests de orden simulan cambios de centroides, no datan episodios económicos. |
| D02/D03 | Nivel y forma | Parcial. Se preservó la logística con interceptos libres y se igualaron pesos al construir referencias; no se reentrenaron redes con balance cruzado mes×clase. |
| E01–E04 | Vistas financieras, RFF por familia concatenadas, score logístico retenido y ocupación de hojas LightGBM retenida | Probado en esos espacios. Se reutilizan resultados agregados de EBM y atención; no había embeddings individuales archivados y no se volvieron a entrenar GLS, CatBoost, GAM ni atención para esta pregunta. Contrastivo pendiente. |
| F01–F05 | Con/sin uso de tarjeta, NA aparte, mediana por segmento y shrinkage por soporte/dispersión | Probado en RFF. El segmento con tarjeta se aproxima a agosto, no identifica julio. No se interpretan segmentos como nuevos meses. |
| G01–G06 | Mediana de tres espacios con peso por espacio (no por número de implementaciones), shrinkage, cap ±0,30 pp; banco de controles y análisis positivo/negativo | Probado. Stacking macro libre no ajustado; no hay evidencia de complementariedad robusta ni justificación para fijar una regla alcista a partir de julio. |
| H01–H05 | Pareto depurado, regret, escenarios de nivel y perturbación, aproximación de CDF de conteo | Probado. La frontera histórica no imputa estrés faltante. Las probabilidades de régimen son escenarios, no estimaciones. |
| I01/I04 | EBM congelado, comparación contra v7 y atención, macro común y adaptativa | Ablación integrada; atención solo como referencia previa. |
| I02/I03 | Ensamble EBM+atención, beta/isotónica y calibración por segmento OOT | No ejecutado: queda abierto; no atribuir a las salidas agregadas una evaluación OOT nueva. |
| M01 | Envolvente convexa independiente por clase: rango mediante LP sobre masas conjuntas | Nuevo. Identifica conjuntos sin imponer una tasa única cuando las fuentes se solapan en la dirección de clase. |
| M02 | Separar la influencia de una fuente negativa de la positiva | Nuevo. En agosto el sesgo RFF proyectado está casi íntegramente en la referencia negativa, pese al mayor peso efectivo de julio entre positivos. |
| M03 | Replicar el contraste de referencia con soporte fijo en KDE, no solo con centroides | Nuevo. La mediana por fuente también reduce el rebote en agosto, pero no transfiere a junio ni a julio como tasa directa. |
