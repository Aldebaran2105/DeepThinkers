# T010 · Selección y entrega

Se compara `J = MAE medio + 0,25 × MAE máximo` sobre los tres folds rolling, preservando julio. Se revisa por separado embargo, diagnóstico oracular y stress. La [frontera](../experiments/competitive-summary-v2/pareto.csv) se mide en media y máximo; el regret sintético se informa aparte donde es comparable. Complejidad operativa: uniforme < logística compartida < ensemble/mezcla. Una menor J exploratoria al mover arbitrariamente la tasa hacia un shock no es evidencia de generalización.

| Candidato de referencia | Jun | Jul | Ago | Media | Peor | J |
|---|---:|---:|---:|---:|---:|---:|
| TADQ v6 | 16,99 | 343,99 | 32,95 | 131,31 | 343,99 | 217,31 |
| Mediana uniforme | 17,72 | 349,98 | 40,14 | 135,95 | 349,98 | 223,44 |
| CatBoost PCC congelado | 17,25 | 343,83 | 113,38 | 158,15 | 343,83 | 244,11 |
| Logística PCC T002 | 16,99 | 344,00 | 84,57 | 148,52 | 344,00 | 234,52 |

El MAE de v6 en embargo es 343,24 / 33,70; el de la mediana, 350,93 / 40,99. Es prueba de sensibilidad temporal, no verificación de disponibilidad real. La mejora rolling frente a la mediana uniforme es 4,64 clientes/lote (3,4 %) y frente al CatBoost PCC es 26,84 (17,0 %). No es una medida de mejora esperada en octubre. El v6 del programa reproduce los cinco MAE temporales de T002 a tolerancia absoluta `1e-8`.

Los candidatos tienen propósitos distintos: v6 utiliza composición y una ubicación de interceptos, la mediana prescinde de las variables individuales. Las dos opciones predicen respectivamente **19,065812 % / 13 012** y **18,787643 % / 12 822** clientes, con desviaciones entre lotes de **9,02** y **0,30**, y rangos **632–664** y **641–642**. El delta agregado es 190 clientes; no significa que una tasa esté validada contra la verdad. No se usa el leaderboard para decidir.

Se conserva **v6 como principal** y **mediana como respaldo**. Huber en interceptos redujo J a 212,12, pero el contraste efectivo fue un solo mes ya examinado. La mediana de mezcla con 40 % de shock redujo J a 203,02 sin evidencia que sustente ese peso y empeorando junio. El mayor beneficio micro consistente no apareció. Un tercer archivo sería otra decisión de tasa, no una diversificación validada; no se justifica. Revisar calidad de datos y activar el respaldo si se confirma degradación de insumos; no si solo se sospecha otro régimen de demanda.

**Archivos congelados:** [principal](../submissions/final_primary.csv), [respaldo](../submissions/final_robust.csv), [manifiesto](../artifacts/final-v1/manifest.json) y [modelo](../artifacts/final-v1/model.joblib). Se comparó byte a byte con el reentrenamiento oficial y se ejecutó un validador independiente sobre ambos. El [benchmark de selección](../experiments/competitive-selection-v2/experiment_master.csv) y el [gráfico de entrega](../experiments/competitive-figures-v1/delivery.png) quedan locales. No se envió ningún archivo.

En la [frontera operativa de cuatro ejes](../experiments/operational-frontier-v1.csv), v6, mediana y v6 reconciliado a mediana no se dominan simultáneamente. El tercero mejora el regret medio de la mediana por solo 0,08 y el MAE rolling por 0,25, con un scorer adicional y la misma ancla: no compensa un tercer candidato. No se imputan scores de stress a candidatos que no participaron del mismo panel.
