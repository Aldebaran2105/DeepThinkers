# Supervisor de investigación

- Estado: **review_complete_budget**. Conservaría EBM+RFF acotada. Las tres variantes pasaron el control de mezcla exacta, pero ninguna mejoró embargo ni corte alguno fuera de julio, y todas empeoraron rolling y normal. El control comprueba que la regla recupera la prevalencia cuando solo cambia la mezcla; no distingue un cambio de prevalencia de una deriva alineada con el contraste entre clases. La mejor oportunidad pendiente es medir esa confusión directamente, no ensayar otra corrección RFF. Harían falta varios cortes internos etiquetados, consecutivos y no reutilizados, con conteos reales y resúmenes RFF por clase calculados offline y sin exportaciones. Los resúmenes por clase permitirían diagnosticar la deriva después de congelar las predicciones, nunca alimentarlas. Antes de abrir las etiquetas habría que fijar el diagnóstico, el umbral de mejora en MAE de conteos y la comparación con la referencia, incluyendo embargo y normal. Con los cuatro cortes y los cinco folds ya reutilizados, otra variante solo aportaría evidencia retrospectiva.
- Lima: 2026-12-04T03:26:00.018104-05:00; corte 2026-12-04T16:59:00-05:00.
- PID supervisor: 59348; agente: None; ejecutor: None.
- Iteración: 18; experimento: None; acumulado: 1089.6 s.
- OpenCode: 18/18 invocaciones; CPU máximo 2 hilos de cómputo configurados; GPU no usada.
- Siguiente: sin nueva ronda automática.
- Champion: EBM + mediana RFF acotada; sin mejora promovida.
- Resultados terminados: 01-contraste_ortogonal_asimetria_entre_fuentes, 02-ganancia_radial_momento_sin_prevalencia, 03-huber_residuo_localizado_rff, 06-deriva_comun_por_segmento_historico, 07-envolvente_monotona_de_fuentes, 11-atenuacion_radial_rff_compartida, 14-intervalo_rff_atenuacion_por_clase, 16-factor_comun_mediana_rff, 17-consenso_espectral_mediana_bicuadrada.
- [Checkpoint](supervisor_checkpoint.json).
- V2 · perspectiva: auditor estadístico independiente · cierre; presupuesto 60 min.
