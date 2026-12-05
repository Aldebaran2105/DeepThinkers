# Micro predictivo — bloques E y B local

## Resultados

Cinco folds completos, 30 filas y 501,75 s en CPU. `v7_full` reproduce MAE, tasa y MAE oracular de referencia a `1e−8`; todos los brazos mantienen la misma tasa por fold a `1e−10`.

| Brazo | Rolling | Normal | Shock | Embargo | Oráculo rolling | Oráculo embargo |
|---|---:|---:|---:|---:|---:|---:|
| v7_full | 126,071 | 17,062 | 344,090 | 189,001 | 17,890 | 18,365 |
| EBM | 126,013 | 16,974 | 344,090 | 188,986 | 17,743 | 18,124 |
| Atención completa | 126,076 | 17,069 | 344,090 | 189,008 | 17,718 | 18,018 |
| TabM-lite local | 126,093 | 17,095 | 344,090 | 189,001 | 17,737 | 18,051 |
| Ensamble fijo/OOT | 126,009 | 16,969 | 344,090 | 188,989 | 17,711 | 18,101 |

Solo agosto rolling permitió ajuste OOT (junio entrenado con mayo; julio con mayo y junio). La grilla volvió a seleccionar **25/50/25**: objetivo 18,066 contra 18,124 del siguiente candidato. Los otros cuatro cortes usaron fallback. Por tanto, `ensemble_oot` es idéntico al fijo en los cinco folds: no hay ganancia atribuible al ajuste. Frente a EBM el ensamble baja solo 0,0034 de MAE rolling, pero sube 0,0033 en embargo. **No promover por estos resultados.**

## Diseño

- Cinco cortes congelados: rolling junio, julio y agosto; embargo julio y agosto. Solo entrenamiento etiquetado de mayo–agosto de 2025, con los meses permitidos para cada corte. Diez semillas congeladas y 20 pseudolotes por partición. La fecha sirve para separar los cortes y estimar interceptos históricos, no como predictor de clientes. Sin cartera oficial, pesos preentrenados, Kaggle ni edición de congelados.
- Macro y guardia `v7_full` idénticas en todos los brazos. Se compara v7, EBM con su configuración existente, atención multivista entrenada sobre toda la historia del fold (no es la variante previa al 75 %), y un ensamble de sus logits centrados. Como brazo separado, `tabm_lite` es una implementación local inspirada en TabM/BatchEnsemble con ocho submodelos, tres capas compartidas de ancho 64, escalas y sesgos por miembro, 18 épocas y promedio de probabilidades. No equivale al paquete íntegro TabM ni influye en la selección del ensamble. Todo entrenado desde cero.
- `ensemble_fixed`: pesos v7/EBM/atención 25/50/25. `ensemble_oot`: los mismos pesos salvo que haya dos meses históricos OOT elegibles bajo el protocolo correspondiente. Cuando los hay, se evalúan 15 ternas de pesos con paso 0,25; se minimiza el MAE oracular medio por mes OOT más la distancia cuadrática al prior (coeficiente 1). Cada bloque OOT tiene un ajuste más antiguo y sus etiquetas estaban disponibles en la historia externa. Los pesos quedan fijados antes de usar etiquetas del corte externo; las etiquetas de ajuste solo intervienen en el diagnóstico in-sample, no en la optimización de pesos.
- MAE y MAE oracular (tras sustituir la tasa pronosticada por la observada) usan `run_v8.evaluate`; el primero es conteo esperado no redondeado por pseudolote. No se interpreta la mejora oracular como mejora de forecast. Medias por fold, sin ponderar por tamaño; «normal» = junio y agosto rolling, «shock» = julio rolling. Los diez repartos no son meses independientes.
- La separación macro–micro importa especialmente en julio: la tasa de `v7_full` es aproximadamente 18,36 % frente a 28,40 % observada. Su MAE rolling de julio es 344,09; al corregir la tasa al valor observado baja a 19,53. Un modelo micro con la misma tasa no puede eliminar ese sesgo de conteo.

## Auditoría de ajuste

La tabla por ajuste y mes muestra cómo cambian MAE, AUROC, AUPRC, log-loss, Brier y varianza residual al puntuar sobre las propias filas de ajuste frente a OOS con tasa observada. Ese contraste mezcla optimismo de ajuste y cambio de cohorte. Por separado, el contraste emparejado usa exactamente las mismas filas, prevalencia y particiones de junio o julio: el ajuste diagnóstico añade ese mismo mes, sin utilizar meses posteriores. No es un efecto causal puro del sobreajuste (también cambia el tamaño de entrenamiento). No se inventa un ajuste que incluya agosto para construir una comparación que los cinco folds no permiten.

En los 15 pares (cinco brazos × tres cortes) todas las AUROC bajaron OOS y todo log-loss y Brier empeoraron; el MAE oracular solo empeoró en 11/15. En junio rolling, la atención pasó de 16,714 a 16,988 de MAE oracular y de 0,7269 a 0,7083 de AUROC; TabM-lite pasó de 16,855 a 17,122 y de 0,7278 a 0,7119. En julio rolling, EBM empeoró en AUROC (0,7406→0,7361) pero mejoró en MAE oracular (19,376→19,276). La brecha es consistente en métricas individuales, no en la métrica agregada; no debe usarse el ranking in-sample para elegir un asignador por lotes.

## Reproducción

```sh
.venv-tadq/Scripts/python.exe -B scripts/max_micro.py --out experiments/maximum_predictive/micro/reproduction
```

Salidas agregadas y hashes en [`run-v1`](../../experiments/maximum_predictive/micro/run-v1/). `fold_metrics.csv` es la tabla homologable; `oot_eligibility.json` registra pesos, candidatos descartados y pérdidas de la grilla; `audit_in_sample_oos.csv` y `audit_matched_month.csv` separan los contrastes. No se guardan predicciones individuales ni pesos del modelo. `publish.py` exporta el panel completo al consolidado común y recupera la varianza residual muestral y la varianza esperada por pseudolote a partir de Brier, sesgo y tamaño de la cohorte, sin usar filas individuales.

Validación: 29 pruebas existentes (`test_core`, `test_v7`, `test_regime`) y comprobaciones sintéticas de fallback, grilla y elegibilidad embargo.
