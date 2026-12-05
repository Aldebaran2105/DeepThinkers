# Aceleración · registro experimental

Estados distinguen ejecución de conclusión. Un archivo de código no equivale a un entrenamiento finalizado; una prueba negativa solo se refiere a la representación o configuración ensayada. El [consolidado](../../experiments/acceleration/experiment_master.csv) resume únicamente folds completos por métrica; los fallos y fallbacks se preservan en cada rama.

| Línea | Prueba prevista o implementada | Limitación que debe acompañar el resultado |
|---|---|---|
| A01–A07 | MLP y alineación condicional, alternativas latentes según el registro de la rama `representation` | Con un dominio fuente, la penalidad interdominio no se puede estimar. Un fallback a MLP no es evidencia sobre GLS. Separar adaptación de tasa de composición. |
| B01–B09 | Comparación de cuantificadores de score y geometrías conjuntas en `quant` | Diferenciar variantes exactas, aproximaciones operativas y uso de referencias retenidas. |
| B10 | Red de histograma fijo como comparador | `PARTIALLY_TESTED`: no es una réplica del histograma diferenciable aprendido de HistNetQ. |
| B11/F06 | Deep Sets por gradientes explícitos, bolsas simuladas por dominio y clase | El objetivo entrena proporción de bolsa, no MAE oficial directo; no confundir validación de bolsa y temporal. |
| C01 | Dos particiones continuas, logística y expansión spline regularizada; inicio múltiple y EM de control | Teisseyre–Mielniczuk adaptado: solver directo, odds truncados, validación fuente retenida; no réplica literal. |
| C02 | CPSM con embeddings | `NOT_IMPLEMENTED`; se requiere exportar representaciones de ancla y Z compatibles y validar condicional por separado. |
| C03 | Penalidad de tasa cuadrática a v7, dos intensidades | Contrastar con mezcla posterior lineal: una penalidad puede cambiar pendientes condicionales. |
| C04 | SEES reducido | `NOT_IMPLEMENTED`; no se considera descartado empíricamente. |
| D01–D06 | Matriz emparejada; auditoría amortización; pesos fijos; mediana; fiabilidad continua; proyección y centro regional | No se aprenden pesos a partir de un fold objetivo. La banda es compatibilidad, no cobertura; no se implementa minimax específico. |
| E01–E04, E11–E12 | Rama `micro`, EBM, Elastic Net, expansión/multitarea y stacking/calibración OOT según outputs | Solo folds con OOT realmente elegible informan la calibración; revisar cualquier fallback. |
| E05–E08 | Rama `domains`, expertos y pérdidas por mes | No confundir igualar pérdidas con invariancia causal. Usar macro fija. |
| E09 | MLP tabular de la rama `representation` | Desarrollos FT-Transformer/TabM distintos solo si se materializan, no se imputan al MLP. |
| E10 | Foundation models preentrenados | `NOT_IMPLEMENTED`. El entorno inicial no tenía PyTorch y no se verificó procedencia y compatibilidad de pesos externos; no implica inviabilidad universal. |
| E13 | Bases no lineales y árboles de las ramas `micro`/`conditional` | Screening parcial de formas e interacciones, no búsqueda simbólica. |
| F01–F03 | Componentes latentes separados | Una prueba de encoder no equivale a estimar conjuntamente estado, prevalencia e incertidumbre. Arquitectura completa `NOT_IMPLEMENTED`. |
| F04 | Probabilidad de objetivo adaptativa condicional a Z en CPS | `PARTIALLY_TESTED`: no se reentrenaron cuantificadores por segmento independiente. |
| F05 | Contraste de espacios y banco de cuantificadores | Consultar la separación por rama; no contar una mediana como evidencia de independencia. |
| F07a | Auditoría de influencia en DFM de amortización: contribuciones firmadas, eliminación de un campo, referencias y clipping estrecho | Prueba de estabilidad de una señal aparente, no calibración del pronóstico con julio. |
| F07b | Contraste pareado entre penalidad de likelihood y shrinkage exterior | Ambos se aplican con reglas congeladas; no tienen equivalencia al poder cambiar pendientes. |
| F07c | DFM ortogonal a la deriva histórica de momentos por clase; retirada al 50 % y al 100 % | Solo identifica tasa si la señal de clase que queda fuera del subespacio histórico es suficiente y la deriva futura sigue aproximadamente ese subespacio. Con un mes, fallback explícito. |

## Estados por submétodo

- **A01/A03:** `VALIDATED_RETROSPECTIVELY` como adaptación adversarial histórica, no como réplica completa de alineación destino. Condicional vs. marginal probado; no se promociona la tasa DFM.
- **A02/A06/A07:** `NOT_IMPLEMENTED` para contrastivo supervisado, embeddings de hojas y metric learning dedicado. Los modelos de árboles de la rama micro no cuentan como embeddings de hojas.
- **A04/A05:** `VALIDATED_RETROSPECTIVELY` para dos variantes de atención entre vistas, una con reconstrucción enmascarada auxiliar; diez entrenamientos. El denoiser supervisado no representa todos los autoencoders del catálogo. Atención queda como componente micro experimental, no como estimador macro.
- **B01–B07:** KDEy-ML/HD/CS, Friedman, sweep, TSMax y kernel conjunto ejecutados; GMM de momentos ejecutado en rama separada. `EMPIRICALLY_REJECTED` **como tasas directas de esta ronda**, no como familias universales.
- **B08:** `EMPIRICALLY_REJECTED` como tasa directa para el histograma suavizado conjunto de logística y LightGBM, no para toda distribución de scores.
- **B09:** `VALIDATED_RETROSPECTIVELY` para una razón de densidades logística cuadrática truncada; no finalista. OT-W1 es el comparador geométrico escalar, no Sinkhorn de embeddings.
- **B11:** `EMPIRICALLY_REJECTED` como tasa directa en la configuración de Deep Sets probada (159,22 rolling). No se descarta aprendizaje de bolsas condicional a otros mecanismos.
- **C01/C03:** `VALIDATED_RETROSPECTIVELY` para las doce variantes continuas y su control; no finalistas. Conflicto entre recuperación parcial en julio y rebote de agosto. El EM de RCC no convergió dentro del límite, el brazo de optimización directa es distinto.
- **D03:** `PROMISING` solo como pieza experimental: mezcla RFF 10 %. Menor media rolling/embargo, mayor error normal y pérdida en escenarios de caída de demanda. No confundir con finalista de entrega.
- **D04–D06:** `PARTIALLY_TESTED`: mediana, fiabilidad por dispersión, centro y proyección regional ejecutados; no se optimizaron minimax, Huber multifuente ni pesos aprendidos.
- **E05–E08:** `VALIDATED_RETROSPECTIVELY` para las configuraciones concretas. Diferencias micro pequeñas; IRM solo activo con ≥2 entornos.
- **E11–E12:** stacking convexo y pendiente logit temporal; no se prueban isotónica, beta, segmentada, multicalibración ni boosting residual OOT. No contar un fallback como calibración entrenada.
- **E01–E04:** `VALIDATED_RETROSPECTIVELY` para EBM con tres interacciones, GAM con dos bases, Elastic Net y multitarea con efectos mensuales penalizados. EBM es el componente simple para la ablación integrada. Elastic Net y multitarea no ganaron en rolling.
- **E09:** `VALIDATED_RETROSPECTIVELY` para MLP y atención financiera de dimensión baja; `NOT_IMPLEMENTED` para FT-Transformer y TabM.
- **F07c:** `EMPIRICALLY_REJECTED` como tasa directa para los dos niveles de proyección ensayados: la retirada total eliminó señal discriminativa junto con deriva. No hay prueba de imposibilidad para una proyección distinta.

No se asignó `THEORETICALLY_IMPOSSIBLE` a ninguna familia implementable ni `FINALIST` a un candidato de entrega. Las alternativas pendientes se indican para evitar equiparar una prueba parcial con el agotamiento de la familia.
