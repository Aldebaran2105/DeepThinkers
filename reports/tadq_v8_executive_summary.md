# TADQ v8 · Resumen ejecutivo

**Decisión: conservar TADQ v7. No se justifica una nueva submission.** No se generó un CSV v8 ni se envió nada a Kaggle.

| Pregunta | Respuesta |
|---|---|
| ¿Encontramos información predictiva adicional? | No que se sostenga entre cortes. La adaptación condicional produjo una señal fuerte en julio, pero grandes errores en junio y agosto. |
| ¿CPSM funcionó? | El prototipo recuperó la prevalencia en controles sintéticos válidos. Con datos reales, la estimación depende demasiado de las anclas y no se recomienda. |
| ¿Hay anclas útiles? | Ninguna de las dos particiones ensayadas pasó el filtro de fiabilidad. En julio, una admitía tasas de **4,05–62,05 %** a tolerancia TV 0,02. |
| ¿Se recuperó información temporal válida? | No se certificó ningún par de acumulados aditivos comparables. La reconstrucción hipotética de momentos produjo varianzas negativas en **2,46–3,72 %** de las filas válidas bajo convención poblacional. |
| ¿Mejoró la estimación macro? | No de forma estable. CPS estimó **30,20 %** en julio (real **28,40 %**), pero **38,73 %** en agosto (real **19,36 %**). Tendencia y Student-t tampoco mejoraron el rolling. |
| ¿Mejoró la composición por lote? | No. Cloglog obtuvo **17,92** de MAE oracular frente a **17,89** de v7. |
| ¿Julio sigue siendo impredecible? | No se encontró un mecanismo fiable para anticiparlo. Un control con X idéntica y tasas reales distintas produjo la misma estimación en ambos mundos. |
| ¿Cuál es el mejor candidato? | **v7**, con **126,07** de MAE rolling, **212,09** de J y **189,00** de MAE con embargo. |
| ¿Cuánto mejoró v8 sobre v7? | No hubo mejora defendible. La alternativa más cercana, cloglog con macro v7, obtuvo **126,10** rolling y **189,01** con embargo. |
| ¿Está justificado otro archivo? | No. Se mantiene el v7 congelado de **13 319 clientes**; su score oficial sigue desconocido. |

[Informe técnico](tadq_v8_technical_report.md) · [Registro de hipótesis](v8_hypothesis_registry.md) · [Tabla maestra](../experiments/v8/experiment_master.csv)
