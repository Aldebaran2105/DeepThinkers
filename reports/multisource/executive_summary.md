# Multisource · Resumen ejecutivo

**Conservar v7 para entrega.** La mediana RFF por fuente con ajuste acotado merece validación adicional. La construcción de referencias explica parte del rebote de agosto, pero no por el simple hecho de que julio pese más entre los positivos.

| Pregunta | Evidencia |
|---|---|
| ¿Pesos distintos por clase? | Sí. Julio aporta **44,09 %** a la referencia positiva y **30,65 %** a la negativa en agosto rolling. |
| ¿Balancear mejora? | No en el contraste clave: la tasa RFF sube de **22,59 % a 22,90 %**, contra **19,36 %** real. |
| ¿Qué pasa al retirar julio? | RFF baja a **19,85 %**; al retirar solo sus negativos, a **19,62 %**. Retirar solo sus positivos eleva la tasa a **22,81 %**. No se recomienda eliminar julio. |
| ¿Sirven referencias independientes? | La mediana por fuente baja el MAE RFF de agosto **110,47→26,54** y el rolling **140,53→112,90**; KDE confirma el efecto local, pero no transfiere a junio y julio. |
| ¿Se puede separar deriva de prevalencia? | En controles con deriva ortogonal, sí. En agosto, la envolvente RFF acepta **15,24–35,38 %** bajo la tolerancia ensayada. No es un intervalo de confianza. |
| ¿Algún segmento estable? | Con uso de tarjeta se aproxima agosto (**32,03 % vs. 32,46 %**), pero pierde julio (**29,61 % vs. 48,07 %**) y difiere mucho entre fuentes. |
| ¿Hay complementariedad? | No robusta. La mediana por espacio reprodujo la elección del score logístico en los folds; el cap limita el costo sin aportar identificación. |
| ¿Hipótesis propias? | Cotas por masas convexas de cada clase, ablación de fuentes por clase y réplica del contraste de referencias en KDE. |
| ¿Mejor normal y mejor ante shocks? | EBM a tasa v7 lideró meses normales (**16,97**). La mediana directa RFF mejoró julio de **344,09 a 295,00**, pero un cambio de mezcla sintético la penalizó hasta **1 898,36**. En el panel común de niveles, el cap por familias obtuvo el mínimo peor regret (**14,97**). |
| ¿Mejor integrado? | EBM + mediana RFF acotada: **122,80 rolling**, **179,63 embargo**, **17,30 normal**, **17,74 oráculo**. Frente a v7 gana **3,27** rolling y **9,37** embargo, pero añade hasta **10,28** en una perturbación de baja demanda. |
| ¿Nuevo CSV? | No. El ajuste acotado mejora el compromiso histórico frente a RFF 10 %, pero no se ha encontrado una señal que justifique cuándo activarlo. Se conservan v6 y v7. |
| ¿Qué falta? | Un corte temporal nuevo, evidencia sobre latencias y estabilidad de los cambios condicionados. Los escenarios no estiman probabilidad de régimen y la segunda fase reutiliza los meses de selección. |

[Informe técnico](research_report.md) · [Registro de hipótesis](hypothesis_registry.md) · [Errores firmados](../../experiments/multisource/signed_errors.csv) · [Escenarios](../../experiments/multisource/scenario_decisions.csv)
