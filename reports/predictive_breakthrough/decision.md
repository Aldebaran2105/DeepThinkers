# Decisión de portafolio · Predictive Breakthrough

**No sustituir v6.** Mantener EBM+RFF acotada como principal, v7 como respaldo y v6 como tercer mecanismo. No generar una salida oficial nueva. Con los tres cortes rolling y seis escenarios de estrés compartidos, la razón es complementariedad, no MAE individual: v6 no es el mejor modelo normal, pero cubre cambios de composición y algunas caídas de demanda ante los que los modelos con cap se parecen entre sí.

## Panel completo: tres cortes rolling y dos con embargo

| Modelo | Rolling | Embargo | Normal rolling |
|---|---:|---:|---:|
| EBM + RFF acotada | 122,80 | 179,63 | 17,30 |
| v7 | 126,07 | 189,00 | 17,06 |
| v6 | 131,31 | 188,47 | 24,97 |
| Segmentado con cap | 121,28 | 173,27 | 18,64 |
| Confirmación Segmentación × Revolution, media amplitud | 122,13 | 178,54 | 17,63 |
| Confirmación Segmentación × Revolution, amplitud completa | 121,58 | 177,62 | 18,13 |

La mejora con embargo confirma el compromiso histórico, no un periodo independiente. La confirmación a media amplitud cuesta menos en meses normales, pero también recupera menos del shock y no cubre el riesgo que aporta v6. [Consolidado y manifiesto](../../experiments/predictive_breakthrough/summary/).

## Comparación marginal con v6

Δ de MAE en 14 pseudo-lotes del mínimo retrospectivo de la terna al cambiar solo v6 (negativo favorece reemplazo):

| Sustituto | Normal | Julio observado | Estrés positivo | Baja demanda | Composición |
|---|---:|---:|---:|---:|---:|
| RFF segmentado con cap | −0,03 | −7,24 | −5,78 | +10,24 | +129,16 |
| Vistas estables con confirmación Revolution | +0,01 | −5,29 | −3,75 | +10,24 | +132,68 |
| Revolution mezcla | +0,02 | −3,65 | −2,48 | +10,24 | +123,88 |
| Revolution temperado | +0,01 | −14,55 | −10,57 | +10,24 | +77,19 |

El mínimo retrospectivo no predice qué candidato gana ni cómo la plataforma computa la posición. La composición es un estrés deliberado, no una frecuencia estimada. Aun así, el costo de retirar v6 no depende solo de ese estrés: la pérdida también aparece ante baja demanda. Excluyendo baja demanda y el resto de escenarios, el punto de equilibrio ilustrativo entre estrés positivo y composición para cap segmentado es **4,3 %** de peso de composición; para Revolution temperado, **12,0 %**. No atribuir esas probabilidades al futuro. En normal, la correlación centrada de errores de los retadores con el principal fue ~0,9997–0,9998, frente a 0,9889 de v6. La diferencia competitiva de los segmentados es sobre todo macro, no asignación radicalmente nueva por lote.

## Qué se aprendió del ajuste condicionado

Confirmación Segmentación × Revolution con peso completo bajó julio rolling de **333,81 a 328,48**, con junio **16,98** y agosto **19,27** (principal **16,99 / 17,61** en junio/agosto). A media amplitud queda en **331,15** en julio y **18,28** en agosto. Vistas estables sin confirmación casi coinciden en julio y agosto. Las coincidencias de signo no aportaron una señal independiente de demanda; la heredada de Revolution vuelve a favorecer un sentido de demanda a costa del otro. No calibrar a posteriori para julio. [Métricas por fold y estrés](../../experiments/predictive_breakthrough/panel/folds.csv) · [Simulación 14](../../experiments/predictive_breakthrough/panel/paired_14.csv).

## Estado de las otras líneas

- [GMNet compacto](gmnet.md): rolling **88,30** con mezcla y embargo **339,57**. La mejora depende de julio rolling; no pasa el cribado para inferencia oficial.
- [Protocolo y código](protocol.md): cross-fitting con scorer idéntico dentro de cada split y comparación intra-fuente emparejada; sin TabICL/TabPFN por autorización no confirmada, sin duplicar el TabM oficial ya evaluado.
- **Cross-fitting y transferencia:** en rolling, el MAE directo OOF vs in-fit fue **134,92 vs 123,58** (RFF de scores), **126,37 vs 124,30** (KDE) y **137,28 vs 126,56** (Sweep). Con embargo ocurrió lo contrario: **158,54 vs 172,86**, **154,88 vs 168,45** y **153,66 vs 168,85**. En los 27 controles emparejados dentro de fuente, el error medio de prevalencia también bajó: **1,78 → 1,40 pp**, **1,83 → 1,48 pp** y **1,43 → 1,14 pp**, respectivamente. El diseño reduce el desajuste de scoring sin estabilizar `P(score|Y)` entre meses; no justifica sustituir la representación del principal.
- 92 pruebas aprobadas; 41 huellas congeladas verificadas. No se usó el leaderboard, ni se generó CSV oficial ni se hizo un envío.
