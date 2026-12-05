# Selección para evaluación manual

**Disponible: `DeepThinkers_RFF_Segmented.csv`.** Está congelado, reproducido dos veces y verificado; no sustituye a ningún envío. Comparación retrospectiva ya disponible: 121,28 rolling / 173,27 embargo / 18,64 normal frente a 122,80 / 179,63 / 17,30 del principal. El mayor valor observado es en periodos difíciles, no una mejora dominante ni confirmatoria. Ver [protocolo](protocol.md).

La recomendación no se basa en la prevalencia exportada ni en feedback público. EBM + RFF acotada es el principal. La comparación de sustitutos evalúa por separado la contribución de v6 y la de v7; no interpreta el mejor de los tres a posteriori como una política que sabe cuál elegir. El criterio prioritario es mantener evidencia histórica y cobertura de regímenes diferentes sin cambiar por una mejora puramente sintética.

**Recomendación final:** si el equipo incorpora el segmentado a su selección manual, reemplazar **v7**, no v6. Mantener EBM+RFF acotada como principal. La terna actual es la opción conservadora si se priorizan exclusivamente los meses normales. No se cambia ninguna selección automáticamente.

**Reglas verificadas:** las bases p. 4 indican que el equipo elige hasta tres envíos reproducibles; no documentan una función automática de mínimo privado. El cierre es viernes 4 a las 18:00, interpretadas como Lima por la sede (p. 2). Validar en el flujo manual qué envíos quedan seleccionados; no esperar al anuncio de las 19:00. No se consultó Kaggle ni se ha efectuado ningún envío.

## Qué cambió en el estrés de composición

v6 promedia probabilidades del scorer sin reconciliarlas a un ancla de prevalencia; por eso responde más a la mezcla de covariables. En junio, al triplicar el peso del top 30 % de propensión v7, este grupo pasa a aproximadamente 56 % de la muestra y la prevalencia remuestreada sube a 23,3 %. v6 estima 23,3 %; el principal se queda en 19,0 % y v7 en 18,7 %. No es que v6 detecte el shock: el remuestreo conserva las etiquetas asociadas a las filas y eleva justamente un grupo ordenado por un scorer relacionado. La variante separada de uso positivo de tarjeta reproduce la ventaja **a amplitudes altas** sin depender de seleccionar por score: en junio con peso 3, 22,4 % real frente a 22,6 % v6 y 19,0 % principal. Con peso 1,25 el principal vuelve a quedar cerca, y el beneficio de v6 no es uniforme. En julio, aun con peso 3, v6 subestima por más de 12 pp en ambas variantes. Con faltantes o errores de escala su adaptación directa también puede resultar contraproducente; las guardias de las otras entregas cubren otro mecanismo.

Los escenarios suaves aumentan la masa del grupo desde ~29–30 % a ~34–39 %; los más fuertes, a ~55–56 %. Sobreponderar clientes activos puede representar una cartera seleccionada, pero ni esas proporciones ni la frecuencia de esos cambios se estimaron. El remuestreo con reemplazo conserva ~58–63 % de filas distintas; reduce el soporte y no simula clientes independientes nuevos. Usar esta prueba como contraste de cobertura, no como probabilidad de que v6 sea el mejor envío.

## Comparación de las 56 ternas

ΔMAE de 14 pseudo-lotes del mínimo retrospectivo respecto de la terna actual; negativo favorece el cambio. Los pesos por régimen son escenarios de sensibilidad, no probabilidades estimadas.

| Sale | Entra | Normal | Julio | Embargo | Positivo | Bajo | Composición suave | Composición fuerte | Calidad |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| v7 | Segmentado | +0,27 | −7,24 | −6,34 | −5,78 | +0,07 | −0,70 | 0,00 | −1,49 |
| v6 | Segmentado | −0,03 | −7,24 | −6,34 | −5,78 | +10,24 | +6,32 | +83,90 | −1,49 |

Cambiar v7 por el segmentado mejora en 51 de los 72 perfiles ilustrativos de ponderación, frente a 15 si se retira v6. Eso no significa 51/72 de probabilidad de mejora. Otra terna, sin el principal y con Revolution temperado, obtiene el mejor mínimo en más perfiles de esa grilla; no se recomienda porque depende de un brazo con MAE normal 21,19 cuya mejora rolling proviene principalmente de julio, y de una ventaja a posteriori sin regla prospectiva. Como contraste no oracular, elegir uniformemente un modelo **antes** del desenlace da 126,59 MAE14 rolling para la terna actual y 124,92 al cambiar v7 por el segmentado; tampoco es el procedimiento de Kaggle. [Regímenes](../../experiments/final_predictive_attack/summary/regimes.csv) · [Sensibilidad](../../experiments/final_predictive_attack/summary/weight_sensitivity.csv) · [Política fija](../../experiments/final_predictive_attack/summary/fixed_policy_comparison.csv).

## Decisión sobre un segundo CSV

No exportar otro. La confirmación Segmentación × Revolution ya evaluada queda en **122,13 / 178,54 / 17,63** (rolling/embargo/normal). En los momentos globales con cap, GLS obtuvo **121,03 / 171,45 / 19,77**, diagonal **121,73 / 177,64 / 17,86**, y elipsoide y peor deriva **120,92 / 176,27 / 19,62**: coinciden en MAE agregado, no necesariamente en las direcciones estimadas. La mediana por clase queda en **121,77 / 178,92 / 17,00**, próxima al principal; no mostró una mejora material ni se evaluó en las ternas de composición. Penalizar deriva histórica tampoco mejoró al segmentado anterior cuando se aplicó dentro de segmentos. No se estimaron penalizaciones distintas por clase ni un nuevo modelo jerárquico de Revolution.

ELSA global directo obtuvo **122,75 / 184,34 / 48,59**, frente a MLLS **120,90 / 184,36 / 44,70**. ELSA global robusto con cap mejoró a **120,86 / 174,50 / 18,52**, pero no demostró una ventaja sobre el mecanismo acotado que justifique otro envío; ELSA segmentado directo tuvo **140,25** de MAE normal. El BBSE segmentado directo mejora rolling (**110,31**) a costa de embargo (**201,16**). Los nuevos cuantificadores se midieron en historia y en shocks de demanda y calidad, no en las ternas del estrés ampliado de composición. [Resultados individuales](../../experiments/final_predictive_attack/summary/individual.csv) · [GMNet: auditoría de semillas y referencias](gmnet_audit.md).
