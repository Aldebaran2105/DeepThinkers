# Last Push · 4 dic. 2026

Sin entrenamiento nuevo. En cinco cortes y 128 particiones emparejadas por corte se verificaron las referencias EBM, FE, 50/50 y E contra el panel archivado. Se probaron promedio de logits, mediana de probabilidades, pesos centrados congelados y decisiones enteras independientes al entero más cercano (vs. largest remainder, que conserva el total). Las probabilidades conservan la macro RFF; las decisiones independientes no fijan el total entero.

No se localizaron vectores individuales ni modelo serializado de CatBoost, ni vectores/modelo FE para septiembre en las rutas locales inspeccionadas. Las exportaciones de estos modelos solo guardaron agregados enteros por lote; no permiten recuperar probabilidades por cliente. Las variantes de tres modelos con E (FE con variables nuevas) son pruebas de sensibilidad, no resultados de CatBoost.

| Variante | ΔMAE14 rolling vs. E | Embargo | Normal |
|---|---:|---:|---:|
| Promedio de logits EBM/FE, total fijo | +0,02716 | +0,02037 | +0,03683 |
| Promedio de logits EBM/FE/E, total fijo (sensibilidad) | +0,02455 | +0,00977 | +0,03320 |
| Mediana EBM/FE/E, total fijo (sensibilidad) | +0,01916 | +0,01814 | +0,02734 |
| Pesos centrados EBM/FE, total fijo | +0,02734 | +0,01897 | +0,03544 |
| E, redondeo independiente | +0,00167 | −0,00195 | −0,00670 |

El redondeo independiente de E mejora agosto en ambos protocolos, pero empeora julio rolling (+0,01842) y embargo (+0,01228). No se encontró una mejora consistente que justifique exportar ni una forma autorizada de reconstruir los scores de septiembre de FE/E/CatBoost. El objetivo numérico no se trató como etiqueta ni como umbral calibrable. Se revalidaron los diez CSV previos y sus 20 lotes; no se abrió una carpeta nueva porque no se creó un CSV. Sin consultas ni envíos a Kaggle. [Panel agregado](../experiments/last_push/summary.csv).
