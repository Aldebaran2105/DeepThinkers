# TADQ Intelligence · especificación, no MVP

**Usuario primario:** planificación operativa. Decide número de plazas de atención y capacidad por segmento agregado. BI verifica cifras; gerencia aprueba supuestos; analítica valida datos. No se autorizan decisiones individuales ni promesas de ingresos.

## Contrato propuesto para el bloque presencial

- Entrada: cartera aprobada, versión de esquema, artefacto confiable, mapa opcional separado (validar unicidad e integridad antes de agregar). No pasar IDs, lotes, fecha ni orden al predictor. Sin mapa, permitir resumen global y segmentos válidos, no inventar lotes oficiales.
- Salida agregada: `run_id`, `model_version`, `fingerprint`, `n`, `rate`, `expected_count`, `lot_counts?`, `segment_counts?`, `quality_reasons`, `adaptation_weight`, `fallback`, `scenarios`, `decision`, `assumptions`. Separar conteo esperado decimal y conteos enteros reconciliados. Los escenarios comerciales jamás se convierten en probabilidades de acierto.
- Flujo: validar estructura → medir cambio/faltantes → ejecutar estimador principal → aplicar guardia → verificar sumas → evaluar escenarios → calcular decisión → revisión humana → exportación agregada. Esquema inválido: rechazar. Guardia parcial: advertir; guardia cero: el modelo puede producir ancla uniforme, pero **bloquear recomendación por segmento** y exigir evaluación humana. Si falta el artefacto principal, v7 solo cuando el entorno y el esquema sean válidos.
- Persistencia local mínima; sin cargas a servicios externos; no guardar filas, scores individuales ni mapas en logs o exportaciones. Supresión de celdas pequeñas, incluidos cruces que permitan reconstrucción; umbral por definir con propietario de datos. Modelo serializado solo de procedencia propia, validado por huella.

| Vista | Pregunta | Alcance |
|---|---|---|
| Resumen | ¿Qué volumen estima y se puede usar? | P0: N, tasa, total, estado, unidades y horizonte |
| Cartera | ¿Dónde se concentra? | P1: segmentos financieros permitidos; lote solo para auditoría |
| Escenarios | ¿Y si cambia el nivel? | P0: tres supuestos y calidad, sin intervalo falso |
| Optimizador | ¿Cuánta capacidad reservo? | P0: captación/costos, puntual vs newsvendor vs robusta; P1 asignación |
| Observatorio | ¿Por qué confiar o abstenerse? | P1: guardias, referencias, historial separado por protocolo |
| Auditoría | ¿Qué se ejecutó? | P0: exportación agregada, huellas, supuestos y límites |

**Arquitectura a construir en sede:** proceso local Python, sin microservicios. UI mínima si hay dependencia aprobada y disponible localmente; si no, CLI + reporte local, sin dependencia web. No se creó código de aplicación ni exportador de producto antes de la ventana. Estimación al nivel de la cartera no supervisa captación. Segmentos propuestos por uso de tarjeta, exposición o amortización con cortes congelados en historia; comprobar tamaño, faltantes y estabilidad antes de mostrarlos como resultado.

**Aceptación:** el flujo completo funciona sin red con una cartera autorizada; una cartera inválida no produce recomendación; el modo degradado no muestra rankings individuales; alterar `q` modifica capacidad, no TARGET; verificación de suma y modelo/fallback visible; exportación carece de registros individuales.
