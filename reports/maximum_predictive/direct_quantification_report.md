# Bloque C — cuantificación directa

Registro de inicio: comparar una variante tabular de GMNet con pooling medio y referencias históricas en los cinco folds congelados. Solo historia mayo–agosto, sin cartera oficial, lotes oficiales, Kaggle ni modificaciones de modelos o resultados congelados.

## Qué se replica y qué cambia

Se consultaron Pérez-Mon, del Coz y González, [*Quantification via Gaussian Latent Space Representations*](https://arxiv.org/html/2501.13638v1), §§3.2–3.5 y 4.2, y el [código de GMNet](https://github.com/AICGijon/gmnet/blob/main/dlquantification/gmnet.py), incluido [`GMLayer`](https://github.com/AICGijon/gmnet/blob/main/dlquantification/quantmodule/other/GMLayer.py). `gmnet_diag_app_variant` reproduce la idea central: proyección por fila con sigmoide, densidades gaussianas entrenables, normalización por componente antes del promedio invariante, y regresión de prevalencia con gradiente de extremo a extremo. Se inicializan los centros uniformemente y se usa la mitad de la distancia media al vecino más próximo como desviación inicial. No se usa un clasificador para construir la entrada de la red ni responsabilidades normalizadas entre gaussianas.

**Es una variante, no una réplica de LeQua.** Usa un solo espacio (4 dimensiones, 24 gaussianas, covarianza diagonal desde parámetros de escala), en lugar de nueve espacios de 5 dimensiones y 100 gaussianas cada uno con covarianzas completas. No usa CKA, *Bag Mixer*, datos externos, ni bolsas naturales etiquetadas por prevalencia. El entrenamiento es APP únicamente, por mes histórico: una fuente uniforme por bolsa, muestreo por clase con reemplazo, prevalencia uniforme entre 5 % y 50 % antes de redondear a múltiplos de 1/256. Se minimiza L1 binaria con AdamW (900 pasos, 16 bolsas por paso, 256 filas por bolsa, LR 0,002); no hay selección de época o hiperparámetros con el objetivo. `dqn_mean_app` usa las mismas bolsas, ancho de la representación agregada, cabeza y objetivo, sustituyendo densidades por activaciones latentes con *mean pooling*. Las bolsas de control usan el 20 % de filas separado dentro de cada celda mes × clase: esas filas no ajustan la red, aunque sí participan del preprocesamiento no supervisado de la historia del fold; no se usan para elegir el modelo.

## Evaluación

- `rolling`: junio, julio, agosto; `embargo`: julio y agosto. Se reutilizan splits, diez semillas y 20 lotes sintéticos balanceados de la configuración congelada. El preprocesamiento se ajusta solo con la parte histórica de cada corte y el modelo no recibe fechas, lotes, ID ni orden como predictores.
- `*_macro_shared`: inferencia directa de la tasa mensual sobre todas las covariables del mes; se aplica esa tasa a un mismo scorer logístico histórico mediante ajuste de intercepto. Contrastar con `historical_median_shared` a composición fija; `historical_median_uniform` y `pcc_shared` son referencias adicionales. El scorer histórico comparte coeficientes entre meses y admite interceptos por mes durante el ajuste; para PCC usa la mediana de esos interceptos. No equivale al candidato congelado v7 completo.
- `*_lots`: la red infiere prevalencia por lote sintético sin reconciliación mensual operativa. `rate` es la tasa ponderada por tamaños de lote y promediada sobre particiones; puede diferir de la salida directa para toda la cartera. Este brazo evalúa si una red aprendida sobre bolsas de 256 generaliza a lotes históricos más grandes.
- `mae`: MAE de conteos continuos, promediado sobre los lotes y las diez particiones. `rate` y `actual_rate` son proporciones de 0 a 1. `oracle_mae`: recalcula MAE usando la tasa mensual verdadera y preservando el orden del scorer individual o de las prevalencias de lotes, según el brazo. Para predicciones directas por lote, el desplazamiento logit se pondera por tamaño y se estima por partición. **El oráculo usa etiquetas de evaluación y no es una predicción operativa.** Las etiquetas del corte no entran hasta que se han calculado todas las predicciones operativas.

El control APP mide transferencia entre filas del mismo mes bajo cambios artificiales de prevalencia, no identifica cambios de `P(Y|X)` cuya señal no aparezca en las covariables. Tampoco las diez reparticiones constituyen diez períodos independientes: cuantifican la sensibilidad al reparto dentro de cada uno de los cinco folds.

Como referencia externa a este runner, `v7_full` obtuvo 126,07 MAE rolling y 189,00 embargo en el CSV histórico congelado `experiments/v7-summary-v2/fold_metrics.csv`. No se volvió a entrenar ni se incluyó en las filas nuevas.

## Reproducción

Desde la raíz, con el entorno local Python 3.12 y PyTorch 2.7.1 CPU ya disponible (bash en Windows):

```bash
OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2 PYTHONPATH='src;artifacts/acceleration/deps-torch' \
  .venv-tadq/Scripts/python.exe -B scripts/max_direct.py --run reproduction
```

Cada ejecución usa un directorio nuevo bajo `experiments/maximum_predictive/direct/`, guarda hashes de los insumos, configuración y resultados agregados por fold. El único CSV de datos leído por el script es `datos/entrenamiento.csv`, con `datos/diccionario.xlsx` para identificar las variables. No exporta predicciones individuales ni checkpoints de modelos.

La ejecución `v1` se detuvo antes de exportar el primer fold: las tasas `float32` provocaron que el oráculo por lote no alcanzara la tolerancia de conservación del total. `v2` usa `float64` en el cálculo del oráculo, sin cambiar redes ni predicciones operativas. Se conserva el manifiesto del intento fallido.

Controles ejecutados: las prevalencias APP coinciden con los conteos de clase realmente muestreados; ambos modelos conservan la salida al invertir el orden de una bolsa; la corrección oracular conserva el total incluso cuando recibe predicciones `float32` y los lotes tienen tamaños distintos. En un control sintético la métrica y el oráculo individual reprodujeron la implementación congelada de evaluación.

## Hallazgos

La corrida `v2` completó los cinco folds en 248,26 s acumulados. [CSV consolidado](../../experiments/maximum_predictive/direct/v2/fold_metrics.csv): 35 filas únicas, sin faltantes ni valores no finitos, con las columnas `protocol,month,method,mae,rate,actual_rate,oracle_mae`.

| Método | MAE rolling | MAE embargo | Oráculo rolling | Oráculo embargo |
|---|---:|---:|---:|---:|
| Mediana histórica uniforme | 135,95 | 195,96 | 19,14 | 19,91 |
| Mediana histórica + scorer | 135,71 | 195,90 | 17,89 | 18,37 |
| PCC del scorer compartido | 131,53 | 189,00 | 17,89 | 18,37 |
| DQN APP, mensual + scorer | 289,45 | 265,21 | 17,89 | 18,37 |
| GMNet diagonal APP, mensual + scorer | 304,74 | 297,14 | 17,89 | 18,37 |
| DQN APP, lotes directos | 291,62 | 262,93 | 50,51 | 55,15 |
| GMNet diagonal APP, lotes directos | 310,65 | 295,18 | 49,65 | 53,98 |

Los brazos de GMNet por lote también pierden frente a la mediana uniforme incluso después de fijar la tasa global verdadera: 49,65 vs. 19,14 de MAE oracular rolling. La salida por lote no aporta una composición fiable en estas reparticiones.

En agosto rolling, GMNet estimó 12,41 % y DQN 28,53 %, frente a 19,36 % observado. Con la misma composición logística, sus MAE fueron 238,24 y 314,01 respectivamente, frente a 39,98 de la mediana histórica. El oráculo común de 17,11 confirma que ahí el deterioro del brazo mensual se debe a la tasa, no a una pérdida de calidad del scorer. El MAE de prevalencia de GMNet en su control APP también fue mayor en este fold (11,44 pp) que el de DQN (5,65 pp); el diseño no permite atribuir cuánto del fallo se debe a optimización y cuánto a transferencia temporal.

En julio con embargo, GMNet sí se acercó al salto: 20,73 % frente a 18,16 % de la mediana y 28,40 % observado; el MAE mensual bajó de 350,93 a 262,66. La mejora no se trasladó a agosto con embargo: 9,68 % frente a 19,36 % real y MAE 331,63 vs. 40,87 de la mediana.

No promover esta variante ni interpretar el resultado como un descarte de la arquitectura completa de GMNet: se probó una configuración APP compacta, con una sola semilla de modelo y pocos meses reales.
