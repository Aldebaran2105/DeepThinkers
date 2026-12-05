# Programa competitivo final · Resumen ejecutivo

**Principal: EBM + mediana RFF por fuente acotada. Alternativa conservadora: TADQ v7.** Dos mecanismos de decisión; no se recomienda un tercer CSV. Los archivos, verificados en los 20 lotes y listos para evaluación manual, están en [FINAL_COMPETITION_UPLOAD](../../artifacts/FINAL_COMPETITION_UPLOAD/). No se consultó el leaderboard ni se envió nada.

| Método | Rolling | Embargo | Normal | Oráculo |
|---|---:|---:|---:|---:|
| v6 | 131,31 | 188,47 | 24,97 | 17,99 |
| v7 | 126,07 | 189,00 | 17,06 | 17,89 |
| v7 + RFF 10 % | 125,08 | 184,72 | 18,08 | 17,89 |
| Mediana RFF directa | 112,90 | 161,39 | 21,85 | 17,89 |
| Mediana RFF acotada | 122,82 | 179,61 | 17,33 | 17,89 |
| **EBM + mediana acotada** | **122,80** | **179,63** | 17,30 | 17,74 |

- **Qué información nueva hay:** en el estrés de composición de agosto, la prevalencia simulada sube a **24,96 %**, pero las referencias RFF estiman **82–90 %** aun con calidad normal. Es deriva en la dirección discriminativa compartida por las fuentes, no simple falta de soporte numérico. El cap limita el cambio de tasa a **±0,30 pp**.
- **Prevalencia:** la corrección acotada tiene mejor compromiso histórico que la mezcla RFF 10 %, pero no identifica el régimen futuro. La atenuación por exclusión mejora el MAE normal (**17,10**) a costa de una ligera pérdida en rolling y embargo frente a cap base; no se exporta como variante adicional.
- **Mezclas de clase y JCPOT:** QP RFF mejoró embargo (**163,08**) pero perdió rolling (**145,69**). JCPOT directo obtuvo **98,07** en julio, pero **308,61** rolling. Con cap tampoco superó a RFF. DR y balance entrópico no recuperaron el shock.
- **Micro y puntuaciones bajas:** combinar logits de EBM y atención dio el mejor oráculo de la ronda (**17,63**), sin una mejora operativa material que justifique un segundo scorer. EBM a tasa v7 obtuvo **43,36 %** de particiones normales por debajo de 16,166666 frente a **42,58 %** de v7 y **39,45 %** del integrado, entre los brazos incluidos en esa simulación. Las frecuencias retrospectivas no son probabilidades de ganar.
- **Robustez:** v7 es la opción para limitar el riesgo de una corrección errónea. El integrado mejora **3,27** MAE rolling y **9,37** con embargo, pero puede empeorar hasta **10,28** en el estrés con baja demanda. No hay corte independiente nuevo ni estimación válida de la frecuencia de shocks.

El principal estima **13 524 clientes** (19,82 %), **205** más que v7. Dos ajustes separados produjeron el mismo CSV. [Informe técnico](research_report.md) · [Orden manual y reglas](submission_strategy.md) · [Manifiesto de reproducción](../../artifacts/final_competitive_research/reproduction.json).
