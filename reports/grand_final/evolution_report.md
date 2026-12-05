# Evolution · no promover

Cinco folds históricos y diez semillas congeladas. `family_cap` estima por separado la tasa DFM RFF de cada fuente en cada familia, excluye separaciones de norma <0,05, toma mediana por familia y luego mediana entre familias: reduce dominio de una vista, pero puede dar peso a una vista menos informativa. Mantiene ancla v7, 25 % del delta, cap ±0,30 pp, guardia y EBM. No es equivalente a concatenar momentos: en el caso no recortado, concatenar pondera las proyecciones por separación cuadrática; aquí cada familia superviviente cuenta por igual.

| Brazo | Rolling | Embargo | Normal |
|---|---:|---:|---:|
| v7 | 126,07 | 189,00 | 17,06 |
| EBM + cap | 122,80 | 179,63 | 17,30 |
| Mediana por familia + EBM | 124,11 | 179,63 | 18,91 |

Tampoco se justifica cambiar el decisor. Con macro EBM+cap, se compararon redondeo coherente, mediana normal con corrección de continuidad y mediana de mezcla de escenarios ±3 pp (25/50/25). A diferencia del MAE de arriba, todos se evaluaron aquí con conteos **enteros**. El MAE rolling fue **122,787 / 122,792 / 122,792**; con embargo **179,635 / 179,620 / 179,620**. Las medianas independientes no exigen mantener el total. Estos resultados no evalúan una Poisson-binomial exacta ni una distribución calibrada. No hay mejora material.

**Decisión:** conservar ambos CSV originales. El resultado es retrospectivo; no se evaluó estrés adicional para `family_cap`, ni segmentación jerárquica u OOF profundo. No compensa ampliar el barrido antes de observar un corte independiente. [Métricas y decisiones](../../experiments/grand_final/research-v2/).
