# Jornada presencial · sábado 5 diciembre · 09:00–15:00

Asignar roles (una persona puede cubrir varios): coordinación/reglas, ciencia/datos, integración/QA, narrativa/demo. Confirmar qué código, artefactos y preparación se pueden reutilizar; si se exige construcción desde cero, excluir lo no autorizado y reconstruir solo lo viable.

| Hora | Dependencia / actividad | Responsable / salida |
|---|---|---|
| 09:00–09:25 | Reglas, datos, entregables, formato; arranque local | Coordinación: acta, alcance y ruta de demostración |
| 09:25–10:40 | Validar esquema y ruta de inferencia permitida; en paralelo contrato, métricas y caso negocio | Ciencia + integración: artefacto local o fallback, control de suma |
| 10:40–12:00 | Implementar flujo esencial: resultado, guardia, escenarios, capacidad | Integración: ejecución única de fin a fin |
| 12:00–12:45 | Exportación agregada y límites; añadir segmentación solo si lo anterior es estable | QA + datos: salida auditable; capacidad validada |
| 12:45–13:35 | Pruebas de cartera válida/inválida, red desconectada, fallback, unidades, privacidad | Integración + QA: checklist y congelación |
| 13:35–14:30 | Ensayo técnico y ejecutivo, preguntas difíciles y traspaso entre ponentes | Narrativa: guion ajustado a duración oficial |
| 14:30–15:00 | Regresión final, preparar entrega y respaldo, verificar requisitos | Coordinación: versión y evidencias aprobadas |

**Contingencias.** (1) Sin datos nuevos: evidencia histórica separada de demo, cartera de práctica solo si autorizada. (2) Cartera sin etiquetas: inferencia congelada si está permitida; sin score inventado. (3) Nuevas etiquetas: versionar, respetar latencia y aislar holdout; no ajustar con evaluación. (4) Cambia la rúbrica: recortar UI/segmentación primero, proteger inferencia y prueba. (5) Sin entorno/red: CLI antes que UI; si tampoco ejecuta, evidencia local autorizada y caso estático claramente identificado, sin simular ejecución viva.
