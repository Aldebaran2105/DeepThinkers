# Decision Intelligence 2.0 · el valor de política domina en el escenario ilustrativo

Factorial: 4 pronósticos × 8 políticas × 5 folds × 3 captaciones × 3 relaciones de costo × 2 presupuestos × 5 pruebas de demanda = **14 400 evaluaciones**. Para cada par se fijan la misma regla, pesos 25/50/25 y desplazamientos de diseño −3/0/+3 pp, costos y presupuesto (0,9 o 1,3 veces la capacidad de la mediana histórica). Los pronósticos usan sus entradas permitidas. La tasa real del corte se usa **solo** para evaluar demanda observada y perturbarla ex post ±3/±10 pp; no interviene al diseñar políticas. `TARGET` es oportunidad de la cartera en cualquier entidad: q=5/10/20 % es captación hipotética. No hay ROI.

| Pronóstico | Punto | Newsvendor | DRO TV=0,10 | Minimax regret | Flexible con proxy |
|---|---:|---:|---:|---:|---:|
| Mediana histórica | 1 582,52 | 1 208,47 | 1 276,47 | 1 343,81 | 1 410,39 |
| v7 | 1 513,29 | 1 169,28 | 1 237,47 | 1 305,81 | 1 334,83 |
| EBM + cap | 1 488,04 | 1 147,73 | 1 212,81 | 1 281,14 | 1 309,89 |
| Revolution conjunta | 1 136,29 | 1 040,39 | 1 054,06 | 1 067,73 | 1 080,83 |

Promedio descriptivo de los cinco shocks y tres folds rolling; q=10 %, falta:ocio 4:1 y techo 1,3. Tomando mediana puntual y EBM newsvendor, la reducción de **434,79** se descompone, pasando por mediana newsvendor, en **374,05** por política y **60,74** por pronóstico. Si se cambia primero el pronóstico, las diferencias son **94,48** y **340,31**. Esa interacción impide dar un único reparto universal. Revolution parece ganar aquí porque el costo asimétrico y el techo favorecen su sesgo alcista; eso **no** lo hace superior como pronóstico ni permite promoverlo. Un nivel deliberadamente conservador para fechas de demanda alta se puede obtener por política explícita, sin distorsionar la predicción.

## Robustez y regiones de decisión

Minimax minimiza peor pérdida, regret sustrae el óptimo entero por escenario, y DRO maximiza costo esperado sobre `TV(p,w)≤ε`, con soporte fijo y radios 0,10/0,30/1. Transferir masa desde escenarios baratos al más costoso resuelve exactamente el adversario (contraste contra LP). `ε=1` equivale a minimax; ninguno añade escenarios fuera de soporte. [Delage y Ye](https://doi.org/10.1287/opre.1090.0741) motivan conjuntos de distribuciones; aquí no usamos su conjunto de momentos ni calibramos radios a cuatro meses.

Caso EBM agosto rolling, q=10 %, 4:1, techo 1,3: capacidades **1501 / 1500 / 1460** y peor costo esperado **236,42 / 277,68 / 329,18** al ampliar TV. Menor capacidad con más ambigüedad es posible: se protege de resultados tanto de exceso como de falta. En el panel ilustrativo EBM, con shock −10 pp el punto cuesta **465,74** frente a **671,74** del newsvendor; con +10 pp, **3 621,35** frente a **2 797,35**. Con costos simétricos, opciones DRO de radio bajo aparecen entre los mínimos del panel promediado; con 4:1 o 9:1 y techo 1,3 gana newsvendor en el agregado de los cuatro pronósticos y cinco folds. Con techo 0,9 aparecen empates por saturación: no forzar un ranking. La tabla por periodo permite que el jurado compruebe inversiones; p. ej. en junio observado el punto EBM cuesta **2,80** y el newsvendor **205,30**, en julio **2 672** y **1 848**.

[Comparación por periodo](../../../experiments/grand_final/v2/fair_policy_comparison.csv) · [DRO y regret](../../../experiments/grand_final/v2/robust_optimization_results.csv) · [Valor de información](value_of_information.md).
