# Capacidad bajo incertidumbre

Para demanda operativa `d=qD`, pérdida `u(d−C)₊+o(C−d)₊`. La subderivada de la pérdida esperada sitúa el óptimo continuo en un cuantil `u/(u+o)` si ambos costos son positivos, lineales y constantes y se dispone de una distribución de demanda. No sustituye restricciones de plantilla, turnos, tiempos ni costos fijos. Para capacidad entera el experimento enumera de 0 al techo del máximo simulado y desempata por la menor capacidad. Minimax regret minimiza el máximo exceso frente a la mejor decisión entera en cada escenario: no garantiza protección fuera del conjunto. El punto y la mediana son equivalentes con los pesos y escenarios simétricos elegidos.

En los tres folds rolling, con captación hipotética 10 %, costos 4:1 y los tres resultados de estrés con igual peso:

| Política | Costo simulado | Capacidad ociosa | Demanda no atendida |
|---|---:|---:|---:|
| Mediana histórica | 1 225,98 | 36,56 | 297,36 |
| v7 puntual | 1 147,93 | 45,48 | 275,61 |
| EBM + RFF puntual / mediana escenarios | 1 117,70 | 47,70 | 267,50 |
| Newsvendor | 756,51 | 140,26 | 154,06 |
| Minimax regret | 896,87 | 102,73 | 198,53 |

El costo de protección es visible: con demanda observada sin perturbación en junio, EBM puntual recomienda 1 249 plazas y cuesta 2,80; newsvendor recomienda 1 455 y cuesta 205,30; robusta 1 373 y 123,30. En julio observado, newsvendor cuesta 1 848 frente a 2 672 del punto, pero sigue sin cubrir el shock. No se ordenan políticas fuera de esos supuestos; costo bajo en el promedio no es un ahorro real.

**Asignación.** Para capacidad entera, con recurso unitario común y límites por segmento, cada plaza adicional ofrece beneficio marginal esperado decreciente `v_g E[clip(d_g−x_g,0,1)]−c_g`. Elegir sucesivamente el mayor margen positivo da el óptimo en este caso separable; usar LP/MILP si cambian restricciones. El ejemplo asigna **80/16/24** y obtiene **338** unidades netas hipotéticas, frente a **285** con reparto casi uniforme truncado que usa 110 plazas. No atribuir toda la diferencia a segmentación: también cambia el presupuesto usado.

[810 filas de costo, ocio, no atendidos y regret](../../experiments/grand_final/decisions-v2/simulated_business_value.csv) · [Asignación sintética](../../experiments/grand_final/decisions-v2/synthetic_allocation.csv). Referencias metodológicas: [Elmachtoub y Grigas, Smart “Predict, then Optimize”](https://doi.org/10.1287/mnsc.2020.3922) motiva separar pérdida predictiva y decisional; aquí **no** se entrena con su pérdida SPO. [Arrow, Harris y Marschak](https://doi.org/10.2307/1906813) fundamentan la decisión de inventario bajo demanda incierta.
