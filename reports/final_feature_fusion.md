# Final Feature Fusion · 4 dic. 2026

Cinco cortes congelados, 128 particiones emparejadas por corte, MAE de conteos enteros en 14 pseudo-lotes. No usar septiembre para seleccionar. Los mismos meses evaluados con rolling y embargo no son observaciones temporales independientes. Un intervalo Monte Carlo mide sensibilidad a las particiones del mismo panel, no generalización temporal.

- **A:** EBM y FE congelados de caché; una reproducción de E contrastada por semilla contra sus métricas previas. Fusión simple `1/3 EBM + 1/3 FE + 1/3 E` y `1/2 EBM + 1/2 E`, sin mover la macro. Correlaciones de residuos por fila y de errores de lote centrados en cada corte.
- **B:** proyección de una vista RFF conjunta de montos absolutos, ratios y percentiles globales, positivos y condicionados; la vista se añade a las vistas originales del RFF, y se prueba también sola como diagnóstico. La proyección conjunta pondera cada vista por su separación cuadrática entre clases, según se deriva al concatenar los momentos; no se ajustan pesos en destino. Conserva ancla, guardia, mediana por fuentes y cap de **±0,30 pp**. La comparación mantiene el scorer EBM; solo cambia la tasa. Las transformaciones se aprenden exclusivamente con historia. Un percentil reestimado en el mes destino tiende a uniformizar el margen de la variable, quitando la señal de desplazamiento que se busca medir; no se usa ese ajuste ni como candidato ni como prueba con el destino.
- **C:** ablaciones de exclusión individual sobre E con el mismo FE y macro: percentiles (incluidas brechas de rangos), normalización robusta, ratios financieros e indicadores de cero/faltante. Estos últimos no declaran que cada faltante sea estructural. Los efectos son condicionales a las otras familias y no suman necesariamente.

Las bases oficiales (p. 4) limitan a **10 envíos diarios por equipo** y **hasta 3 selecciones reproducibles**. No se consultó Kaggle; el equipo debe comprobar manualmente el cupo usado y la vigencia de la prórroga. Al inicio se validaron los siete CSV existentes y sus 20 lotes.

Control sintético de representación, sin datos del destino: un desplazamiento uniforme elevó el rango medio de **0,500 a 0,680** usando una referencia fija; reestimando la distribución en destino volvió a **0,500**. Esto ilustra la pérdida potencial de señal marginal, no demuestra que los rankings fuente mejoren la cuantificación real.

## A y B · resultados

**A.** ΔMAE14 entero rolling/embargo/normal frente al 50/50 previo: fusión de tres **−0,00353/−0,00725/−0,00391**; EBM + E **−0,00670/−0,01869/−0,00837**. Ambas pierden agosto rolling y ambas tienen peor MAE14 que E puro en los tres bloques. Correlaciones centradas por lote: **0,99457–0,99669** (EBM/E) y **0,99764–0,99881** (FE/E). La complementariedad es débil; no exportar. [Resultados](../experiments/final_feature_fusion/a/folds.csv).

**B.** ΔMAE14 contra RFF original con scorer EBM fijo: vista añadida **−0,05804/+1,87109/−0,08705**, vista sola **+2,14323/+9,47015/+0,78599**. La vista añadida acerca la tasa a la verdadera en agosto rolling, pero agrava la subestimación en junio rolling y ambos embargos; julio rolling conserva la tasa original por el cap. En embargo el sesgo firmado pasa de **−9,7354 a −9,8070 pp** (julio) y **−0,6665 a −0,7185 pp** (agosto). Una vista reducida sin percentiles de positivos y condicionales también perdió embargo (**+2,25642**). Se conserva la macro original. [Tasas y proyecciones](../experiments/final_feature_fusion/b_full/rates.json).

En la vista añadida completa, la discrepancia no es un efecto del muestreo de pseudo-lotes: el MAE14 aumenta **2,45592** en julio embargo y **1,28627** en agosto embargo; los semianchos Monte Carlo son 0,01224 y 0,05011. La mejora rolling depende de agosto (**−0,28627**) y compensa un retroceso en junio (**+0,11217**).

El error absoluto medio de tasa en los cinco cortes también empeora: **4,05931 pp** original, **4,08062 pp** con la vista añadida y **4,25925 pp** con la vista sola.

## C · Ablaciones y decisión final

ΔMAE14 entero frente a E completo; positivo significa que quitar la familia empeoró el resultado. Se verificaron las huellas del panel y las 128 comparaciones emparejadas por corte.

| Familia retirada | Rolling | Embargo | Meses normales |
|---|---:|---:|---:|
| Percentiles | +0,00930 | +0,01172 | +0,01367 |
| Normalización robusta | +0,02902 | +0,01032 | +0,03125 |
| Relaciones financieras | +0,02790 | +0,02009 | +0,04102 |
| Indicadores de cero/faltante | +0,01711 | +0,04102 | +0,02567 |

Los efectos son pequeños y condicionales. Quitar los indicadores produjo el mayor deterioro en un corte: **+0,07366** en agosto embargo (intervalo Monte Carlo por particiones: **+0,03918 a +0,10814**, no temporal). Los demás intervalos por corte incluyeron cero. No hay evidencia para depurar E ni para cruzar cambios de familias, scorers o macro. [Ablaciones emparejadas por corte](../experiments/final_feature_fusion/c_full/matched_against_e.csv).

**Cierre:** mantener E completo como experimental ya exportado y EBM + RFF acotada como principal. `artifacts/FINAL_FEATURE_FUSION_UPLOAD/` queda vacía. Siete entregas anteriores preservadas; 118 pruebas aprobadas. Sin nueva inferencia de septiembre, consulta de Kaggle, envío ni cambio de selección.
