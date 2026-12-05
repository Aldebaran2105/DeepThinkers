# GMNet: auditoría de transferencia

Se reprodujo el modelo de tres espacios, covarianza completa, CKA y mezcla de bolsas. Se mantuvieron los lotes y las bolsas de entrenamiento fijos al cambiar dos veces la inicialización de la red. También se probó CKA más fuerte (0,05 frente a 0,01) y se restringieron, por separado, las bolsas al mes más antiguo o al más reciente, manteniendo el preprocesamiento del fold. Estas últimas ablaciones no equivalen a embargo: siguen utilizando el diseño no supervisado del historial permitido para ese fold.

| Brazo | Rolling | Embargo |
|---|---:|---:|
| Receta original, réplica | 88,30 | 339,57 |
| Inicialización 2 | 242,84 | 623,56 |
| Inicialización 3 | 56,46 | 350,82 |
| CKA 0,05 | 152,51 | 162,16 |
| Réplica + calibración lineal en bolsas reservadas | 142,28 | 227,11 |
| Réplica + delta GMNet acotado sobre macro EBM+RFF, scorer logístico | 121,18 | 177,56 |

En julio rolling, la receta original estima **28,41 %** y en embargo **18,44 %** para la misma cartera (real: **28,40 %**). Con el diseño rolling fijo, al restringir las bolsas a mayo o junio por separado estima **18,16 %** o **18,74 %**. Esto muestra dependencia de entrenar con ambos meses en la receta original; no demuestra que exista una señal transferible de demanda. Con las mismas bolsas e inicializaciones alternativas, julio rolling va de **28,41 a 42,44 %**; agosto embargo va de **28,97 a 43,09 %**. La calibración se ajusta a la tasa de bolsas internas, no a filas destino: reduce el fallo en embargo de la réplica, pero empeora rolling. No se probó calibrar estados latentes de manera independiente.

La señal acotada limita el daño, pero no resuelve su origen; su composición procede de logística, no es una réplica del pipeline EBM. El CKA más fuerte mejora embargo a costa de rolling, sin contraste multisemilla para esa variante. Con solo los mismos cuatro meses y sin estabilidad de inicialización, **no exportar GMNet ni promover su integración con RFF**. [Métricas exactas y diagnósticos por fold](../../experiments/final_predictive_attack/gm-audit/folds.csv).
