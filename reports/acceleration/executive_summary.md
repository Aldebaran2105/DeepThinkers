# Aceleración experimental · resumen ejecutivo

**Decisión: conservar v7.** No se generó un nuevo CSV. Los candidatos v6 y v7 se conservan intactos. No se consultó el leaderboard ni se hizo inferencia sobre la cartera oficial o envíos a Kaggle.

**Cobertura efectiva:** 12 ramas, 88 brazos con los cinco folds completos (440 comparaciones; incluye controles, fallbacks y combinaciones sin refit), **65,74 min** de tiempos acumulados por rama y **54 pruebas** aprobadas. No se equipararon brazos, familias ni entrenamientos. El registro distingue descartes empíricos de pruebas parciales y pendientes.

La evaluación separa demanda total, composición, julio, meses normales y embargo. Un candidato que ayuda en una de esas dimensiones puede aportar un componente sin justificar una entrega oficial.

**Resultado central:** la corrección RFF al 10 % reduce rolling de **126,07 a 125,08** y embargo de **189,00 a 184,72**. Empeora meses normales (**17,06→18,09**) y en el control de baja demanda añade hasta **11,16 MAE**. Es una alternativa experimental, no una tasa que se deba adoptar por defecto. A macro fija, EBM reduce el oráculo de **17,890 a 17,743** en rolling; la mejora real es de **0,058** clientes/lote. El stacking temporal, disponible efectivamente en agosto, gana solo **0,007** sobre el ensamble de pesos iguales.

**Pruebas que sí cambiaron la evidencia:** la representación GLS aprendida recupera parte de julio, pero no sostiene la tasa en agosto; el DFM de amortización cambia **8,16 pp** al excluir las cuotas pagadas; retirar las direcciones de deriva observadas elimina también **81,43 %** de la separación de clase en agosto. Las fallas conciernen a esas configuraciones, no constituyen una demostración de imposibilidad para toda la familia.

**Qué seguiría investigando:** EBM para composición y RFF 10 % para protección parcial de demanda alta. No sustituiría ninguna de las dos capas de v7 sin verificar el costo en escenarios de caída y en cortes inéditos. El máximo histórico de 77 hipótesis no equivale a 77 familias entrenadas; esta ronda separa explícitamente configuraciones, controles y fallbacks.

| Modelo | Junio | Julio | Agosto | Rolling | Embargo | Oráculo | J |
|---|---:|---:|---:|---:|---:|---:|---:|
| v6 | 16,99 | 343,99 | 32,95 | 131,31 | 188,47 | 17,99 | 217,31 |
| **v7** | 17,02 | 344,09 | 17,11 | 126,07 | 189,00 | 17,89 | 212,09 |
| RFF 10 % + v7 | 17,03 | 339,07 | 19,14 | 125,08 | 184,72 | 17,89 | 209,85 |
| EBM + RFF 10 % | 16,98 | 339,07 | 19,22 | 125,09 | 184,72 | 17,74 | 209,86 |
| EBM a macro v7 | 16,98 | 344,09 | 16,97 | 126,01 | 188,99 | 17,74 | 212,04 |
| Atención multivista a macro v7 | 17,00 | 344,09 | 17,11 | 126,07 | 189,04 | 17,65 | 212,09 |
| OT-W1 | 25,00 | 253,20 | 153,57 | 143,92 | 163,71 | 18,00 | 207,22 |
| CPS spline RCC sin ancla | 166,99 | 106,09 | 330,59 | 201,22 | 155,75 | 17,89 | 283,87 |
| Amortización 50 % + v7 | 169,21 | 173,27 | 188,18 | 176,89 | 126,71 | 17,89 | 223,93 |

El mejor julio y el mejor embargo en bruto no fueron los mejores compromisos. J también favorece algunos brazos que pierden mucho en meses normales. La comparación es retrospectiva y las configuraciones se evalúan en los mismos meses, sin validación externa para corregir el sesgo de selección múltiple.

EBM fue el mejor brazo en meses normales (**16,97**); atención multivista, el mejor a tasa oracular (**17,65**); OT-W1, el mejor rolling de los nueve cuantificadores especializados (**143,92**). La integración EBM + RFF no superó la mezcla RFF sola y conservó su pérdida bajo demanda baja. Las tres hipótesis adicionales fueron la influencia por variable en amortización, el contraste entre penalizar el likelihood y mezclar tasas, y la proyección que elimina direcciones de deriva histórica.

[Informe técnico](research_report.md) · [Registro experimental](experimental_registry.md) · [Tabla maestra](../../experiments/acceleration/experiment_master.csv) · [Pareto](../../experiments/acceleration/pareto_candidates.csv)
